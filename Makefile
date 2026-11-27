# Variables
PORT = 8000
HOST = 0.0.0.0

# Run the development server
dev:
	uvicorn main:app --host $(HOST) --port $(PORT) --reload

# Start the server in production mode (without reload)
start:
	uvicorn main:app --host $(HOST) --port $(PORT)