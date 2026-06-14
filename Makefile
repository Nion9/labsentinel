.PHONY: run sample check test docker clean
sample:        ## run dashboard with sample data (no hardware)
	python3 -m labsentinel run --sample
run:           ## run dashboard monitoring the local machine
	python3 -m labsentinel run --local
check:         ## one-shot CLI report of the local machine
	python3 -m labsentinel check --local
test:          ## run the test suite
	python3 -m unittest discover -s tests -t . -v
docker:        ## build and run via docker compose
	docker compose up --build
clean:
	rm -f labsentinel.db; find . -name __pycache__ -type d -exec rm -rf {} +
