.DEFAULT_GOAL := help

.PHONY: help dev setup run

help:
	@printf '%s\n' 'make dev setup  Install dependencies and configure local settings' \
		'make dev run    Start Chalk Monitor locally'

# "make dev setup" and "make dev run" pass two separate goals to Make.
dev:
	@$(if $(filter setup run,$(MAKECMDGOALS)),:,$(MAKE) --no-print-directory help)

setup run:
	@bash scripts/local.sh $@
