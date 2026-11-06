.PHONY: work build run test

work:
	uv build --clear

build:
	uv build --clear

run:
	PYTHONDEVMODE=1 uv run work

test:
	PYTHONDEVMODE=1 uv run pytest
