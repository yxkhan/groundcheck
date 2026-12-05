.PHONY: demo test serve check
PY ?= python3

demo:      ## run the bundled cases and verify the expected verdicts
	$(PY) -m groundcheck demo

test:      ## run the unit + golden tests
	$(PY) -m unittest discover -s tests -v

serve:     ## start the local web UI on http://127.0.0.1:8000
	$(PY) -m groundcheck serve

check:     ## example: check one answer from the command line
	$(PY) -m groundcheck check -r groundcheck/examples/acme_policy.md \
	  --answer-text "Refunds are issued within 10 business days. Gift cards can be refunded."
