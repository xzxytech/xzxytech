.PHONY: test demo run docker
test:
	python3 -m unittest discover -s tests -v
demo:
	python3 examples/demo.py
run:
	PYTHONPATH=src python3 -m reliable_webhook_gateway
docker:
	docker compose up --build
