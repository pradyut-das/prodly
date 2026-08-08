.PHONY: run smoke sync

run:
	bash ./chorus $(URL)

smoke:
	bash ./chorus --fixture -n 10 -r 3 https://news.ycombinator.com

sync:
	python3 -m venv .venv && source .venv/bin/activate && pip install --upgrade pip uv && uv pip install -e server
