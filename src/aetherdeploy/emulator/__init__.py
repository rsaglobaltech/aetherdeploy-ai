"""AWS Emulator, Amazon's local emulator: where the local environment is deployed."""
from .runner import Emulator, EmulatorError, for_project, project_id

__all__ = ["Emulator", "EmulatorError", "for_project", "project_id"]
