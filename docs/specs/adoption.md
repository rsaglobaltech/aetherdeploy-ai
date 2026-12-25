# Areas found in aetherdeploy

`specgate adopt` read these areas off the code. They are not requirements: they say
where behaviour lives, not what it must do. Specify one behaviour you rely on at a time:

    specgate new "<a behaviour of the area, as the user sees it>"

then write the test that names its REQ id (or name it in an existing test) and
`specgate apply REQ-NNN`. Delete an area from this file once it is specified, or keep
the file as a map — the gate does not read it.

## Agent

- Code: `src/aetherdeploy/agent` · 20 source files
- Tests: none found

## Analyzers

- Code: `src/aetherdeploy/analyzers` · 8 source files
- Tests: none found

## Docker

- Code: `src/aetherdeploy/docker` · 4 source files
- Tests: none found

## Llm

- Code: `src/aetherdeploy/llm` · 4 source files
- Tests: none found

## Preflight

- Code: `src/aetherdeploy/preflight` · 4 source files
- Tests: none found

## Secrets

- Code: `src/aetherdeploy/secrets` · 4 source files
- Tests: none found

## Terraform

- Code: `src/aetherdeploy/terraform` · 4 source files
- Tests: none found

## Cost

- Code: `src/aetherdeploy/cost` · 2 source files
- Tests: none found
