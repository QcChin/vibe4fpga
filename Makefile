.PHONY: install install-uv sync bootstrap gen-skills gen-skills-check test test-e2e clean \
        dev-fpga-project-mcp dev-eda-bridge-mcp \
        dev-instrument-mcp dev-datasheet-mcp dev-waveform-mcp-rs

# Pick up uv / cargo / brew / homebrew-prefix on macOS regardless of shell init.
export PATH := $(HOME)/.local/bin:$(HOME)/.cargo/bin:/opt/homebrew/bin:/usr/local/bin:$(PATH)

PY_PACKAGES := \
    packages/shared/platform \
    packages/shared/mcp-testkit \
    packages/mcp-servers/fpga-project-mcp \
    packages/mcp-servers/eda-bridge-mcp \
    packages/mcp-servers/instrument-mcp \
    packages/mcp-servers/datasheet-mcp

# ── Bootstrap ────────────────────────────────────────────────────────────────
install: install-uv sync

# Developer one-shot: uv tool install . per Python MCP + cargo install for Rust,
# then merge into detected agent host configs and smoke test. End users should
# run scripts/install.sh instead.
bootstrap:
	@bash scripts/dev-bootstrap.sh $(BOOTSTRAP_FLAGS)

install-uv:
	@if command -v uv >/dev/null 2>&1; then \
	  echo "uv $$(uv --version) already installed"; \
	elif command -v brew >/dev/null 2>&1; then \
	  echo "Installing uv via Homebrew..."; brew install uv; \
	elif command -v pip3 >/dev/null 2>&1; then \
	  echo "Installing uv via pip3..."; pip3 install uv --break-system-packages; \
	else \
	  echo "Installing uv via official installer..."; \
	  curl -LsSf https://astral.sh/uv/install.sh | sh; \
	fi

# uv sync each Python package against its editable path-deps.
sync:
	@for pkg in $(PY_PACKAGES); do \
	  echo "  → uv sync $$pkg"; \
	  (cd $$pkg && uv sync --all-extras) || exit 1; \
	done

# ── Host-adapter generator (Claude Code / Codex / OpenCode) ──────────────────
gen-skills:
	uv run --script tools/gen-skills/generate.py

gen-skills-check:
	uv run --script tools/gen-skills/generate.py --check

# ── Tests ────────────────────────────────────────────────────────────────────
test:
	@for pkg in $(PY_PACKAGES); do \
	  echo "  → pytest $$pkg"; \
	  (cd $$pkg && uv run pytest --tb=short -q); rc=$$?; \
	  if [ $$rc -eq 5 ]; then echo "    (no tests collected — accepted, same as CI)"; \
	  elif [ $$rc -ne 0 ]; then exit $$rc; fi; \
	done
	@echo "  → cargo test waveform-mcp-rs"
	@cd packages/mcp-servers/waveform-mcp-rs && cargo test --locked

# Closed-loop regression on examples/ with the real open-source toolchain
# (iverilog + verilator + yosys). Builds the Rust MCP so fleet refs are checked.
test-e2e:
	@cd packages/mcp-servers/waveform-mcp-rs && cargo build --release --locked -q
	@cd packages/mcp-servers/eda-bridge-mcp && \
	  PATH="$(CURDIR)/packages/mcp-servers/waveform-mcp-rs/target/release:$$PATH" \
	  uv run pytest -q -rxs tests/test_examples_e2e.py tests/test_checks.py tests/test_fleet_refs.py

# ── Dev servers ──────────────────────────────────────────────────────────────
# Spawn a single MCP over stdio; intended for ad-hoc debugging. Normal usage
# is via Claude Code / Codex / OpenCode host configs in configs/.
dev-fpga-project-mcp:
	cd packages/mcp-servers/fpga-project-mcp && uv run fpga-project-mcp

dev-eda-bridge-mcp:
	cd packages/mcp-servers/eda-bridge-mcp && uv run eda-bridge-mcp

dev-waveform-mcp-rs:
	cd packages/mcp-servers/waveform-mcp-rs && cargo run --release

dev-instrument-mcp:
	cd packages/mcp-servers/instrument-mcp && uv run instrument-mcp

dev-datasheet-mcp:
	cd packages/mcp-servers/datasheet-mcp && uv run datasheet-mcp

# ── Clean ────────────────────────────────────────────────────────────────────
clean:
	find . -name "__pycache__" -type d -not -path "*/.git/*" -exec rm -rf {} + 2>/dev/null || true
	find . -name "*.pyc" -delete 2>/dev/null || true
	find . -name ".DS_Store" -delete 2>/dev/null || true
	rm -rf packages/mcp-servers/waveform-mcp-rs/target
