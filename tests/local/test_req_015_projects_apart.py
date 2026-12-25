"""REQ-015 — Los proyectos locales no se mezclan."""
from __future__ import annotations

import yaml

from aetherdeploy.emulator import for_project

from .conftest import analysis, make_project, outcome, run_local


def two(tmp_path):
    for name in ("a", "b"):
        (tmp_path / name / "shop").mkdir(parents=True)
        make_project(tmp_path / name / "shop")
    return tmp_path / "a" / "shop", tmp_path / "b" / "shop"


def compose(project) -> dict:
    return yaml.safe_load((project / ".aetherdeploy" / "docker-compose.yml").read_text())


def test_scn_015a_two_projects_with_the_same_folder_name(machine, tmp_path):
    """REQ-015 SCN-015a"""
    a, b = two(tmp_path)
    assert run_local(a)["deployment_result"].success
    machine.busy |= {3000, for_project(a, 3000).port}
    assert run_local(b, analysis=analysis(exposed_ports=[3001]))["deployment_result"].success
    one, other = compose(a), compose(b)
    assert one["name"] != other["name"]
    assert not set(one["services"]["emulator"]["ports"]) & set(other["services"]["emulator"]["ports"])
    assert one["services"]["emulator"]["volumes"] != other["services"]["emulator"]["volumes"]
    assert len(machine.docker.running) == 2


def test_scn_015a_deployed_at_the_same_moment(machine, tmp_path):
    """REQ-015 SCN-015a: neither port is taken yet when both are chosen."""
    folders = [tmp_path / str(n) for n in range(8)]
    ports = {for_project(folder, 3000).port for folder in folders}
    assert len(ports) > 1


def test_scn_015a_a_busy_port_is_skipped(machine, tmp_path):
    """REQ-015 SCN-015a"""
    first = for_project(tmp_path, 3000).port
    machine.busy.add(first)
    assert for_project(tmp_path, 3000).port != first
    assert for_project(tmp_path, for_project(tmp_path, 3000).port).port not in (first, for_project(tmp_path, 3000).port)


def test_scn_015b_port_in_use(machine, tmp_path):
    """REQ-015 SCN-015b"""
    a, b = two(tmp_path)
    run_local(a)
    machine.busy |= {3000}
    machine.log.clear()
    result = run_local(b)
    assert not result["deployment_result"].success
    assert "3000" in outcome(result)["error"]
    assert machine.log == []
    assert len(machine.docker.running) == 1


def test_scn_015b_redeploying_uses_its_own_port(machine, tmp_path):
    """REQ-015 SCN-015b: its own previous containers do not block a project."""
    project = make_project(tmp_path)
    run_local(project)
    machine.busy |= {3000}
    assert run_local(project)["deployment_result"].success


def test_scn_015c_destroy_one(machine, tmp_path):
    """REQ-015 SCN-015c"""
    a, b = two(tmp_path)
    run_local(a)
    run_local(b, analysis=analysis(exposed_ports=[3001]))
    result = run_local(a, "destroy", destroy_confirmations={"local": "local"})
    assert result["deployment_result"].success
    assert [str(b.resolve()) in p for p in machine.docker.running] == [True]
    left = list((machine.home / ".aetherdeploy" / "emulators").iterdir())
    assert [p.name for p in left] == [compose(b)["name"]]


def test_scn_015c_a_copied_folder_does_not_destroy_the_original(machine, tmp_path):
    """REQ-015 SCN-015c: the compose file of a copy still names the original."""
    import shutil

    a, _ = two(tmp_path)
    run_local(a)
    copy = tmp_path / "copy"
    shutil.copytree(a, copy)
    machine.log.clear()
    run_local(copy, "destroy", destroy_confirmations={"local": "local"})
    assert machine.log == []
