.PHONY: run demo test

run:
	python3 server.py

demo:
	python3 server.py --demo

test:
	python3 -m unittest -v
