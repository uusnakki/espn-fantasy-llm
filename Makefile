# Variables
PORT = 8000
HOST = 0.0.0.0

.PHONY: sync dev start

# Install dependencies via uv
sync:
	uv sync

# Run the development server
dev:
	uv run uvicorn main:app --host $(HOST) --port $(PORT) --reload

# Start the server in production mode (without reload)
start:
	uv run uvicorn main:app --host $(HOST) --port $(PORT)