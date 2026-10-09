.PHONY: work build run test

work:
	uv build

build:
	uv build

run:
	set -x PYTHONDEVMODE 1
	uv run work

test:
	set -x PYTHONDEVMODE 1
	uv run pytest
