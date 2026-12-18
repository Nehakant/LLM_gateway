# LLM Gateway

A production-oriented LLM Gateway built with **FastAPI**, designed to provide a unified interface for multiple Large Language Model (LLM) providers, request handling, fallback mechanisms, monitoring, and observability.

## Features

- **Multi-provider support:** Integrate OpenAI, Anthropic, and Google Gemini.
- **Unified API:** Access multiple LLM providers through a common interface.
- **Provider fallback:** Support switching to a backup provider when a primary provider fails.
- **Request validation:** Validate incoming requests using Pydantic.
- **Asynchronous processing:** Built with FastAPI and asynchronous Python libraries.
- **Rate limiting and Redis integration:** Support Redis-based request management.
- **Database integration:** SQLAlchemy asynchronous support with PostgreSQL.
- **Monitoring:** Prometheus metrics for tracking gateway performance.
- **Distributed tracing:** OpenTelemetry integration for observability.
- **Testing:** Automated API tests using pytest.
- **Containerization:** Docker Compose support for running the gateway and supporting services.

## Tech Stack

| Component | Technology |
|---|---|
| Backend framework | FastAPI |
| ASGI server | Uvicorn |
| Data validation | Pydantic |
| LLM providers | OpenAI, Anthropic, Google Gemini |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Cache / Request management | Redis |
| Metrics | Prometheus |
| Tracing | OpenTelemetry |
| Testing | Pytest |
| Containerization | Docker, Docker Compose |

## Project Structure

```text
ai-gateway/
├── app/
│   ├── providers/
│   ├── ...
│   └── main.py
├── grafana/
├── prometheus/
├── tests/
├── .gitignore
├── bench.py
├── docker-compose.yml
├── main.py
├── models.json
├── pytest.ini
└── requirements.txt
```

*Note: Update this structure if your actual folders or filenames differ.*

## Requirements

- Python 3.10 or later
- Docker and Docker Compose (for containerized deployment)
- PostgreSQL (if running the database-backed functionality)
- Redis (if using Redis-backed functionality)
- API keys for the LLM providers you want to use

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/Nehakant/LLM_gateway.git
cd LLM_gateway
```

### 2. Create a virtual environment

```bash
python3 -m venv .venv
```

Activate it:

**macOS / Linux**

```bash
source .venv/bin/activate
```

**Windows**

```bash
.venv\Scripts\activate
```

### 3. Install dependencies

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

## Environment Configuration

Create a `.env` file in the project root and configure the required environment variables.

Example:

```env
OPENAI_API_KEY=your_openai_api_key
ANTHROPIC_API_KEY=your_anthropic_api_key
GEMINI_API_KEY=your_gemini_api_key

DATABASE_URL=postgresql+asyncpg://user:password@localhost:5432/llm_gateway
REDIS_URL=redis://localhost:6379
```

Use only the variables supported by your application's actual configuration.

**Security:** Never commit `.env` files, API keys, passwords, or other secrets to GitHub.

## Running the Application

Start the FastAPI application:

```bash
uvicorn app.main:app --reload
```

The application will be available at:

```text
http://127.0.0.1:8000
```

### API Documentation

FastAPI automatically generates interactive API documentation.

- Swagger UI: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc

## Running with Docker Compose

Start the services:

```bash
docker compose up --build
```

Run in detached mode:

```bash
docker compose up -d --build
```

Stop the services:

```bash
docker compose down
```

## Testing

Run the automated test suite:

```bash
pytest -v
```

Run tests with detailed output:

```bash
pytest -v -s
```

## Benchmarking

The project includes a benchmarking script for evaluating gateway performance.

Example:

```bash
python bench.py --help
```

Use the available benchmark modes and arguments to test throughput, latency, concurrency, provider behavior, and fallback handling.

Useful performance metrics include:

- Requests per second (RPS)
- Median latency (P50)
- 95th percentile latency (P95)
- 99th percentile latency (P99)
- HTTP response status codes

## Monitoring and Observability

The project includes monitoring and observability components:

- **Prometheus:** Collects application metrics.
- **Grafana:** Provides dashboards for visualizing metrics.
- **OpenTelemetry:** Supports distributed tracing and telemetry export.

Monitoring services can be started through Docker Compose when configured.

## Dependencies

The project uses the following Python packages:

```text
fastapi
uvicorn
pydantic
pydantic-settings
openai
anthropic
google-genai
httpx
pytest
sqlalchemy[asyncio]
asyncpg
redis
prometheus-client
opentelemetry-api
opentelemetry-sdk
opentelemetry-exporter-otlp-proto-http
opentelemetry-instrumentation-fastapi
```

## Future Improvements

Potential areas for further development:

- Additional LLM provider integrations.
- Advanced routing and load balancing.
- Improved provider health checks.
- Enhanced rate limiting and quota management.
- More comprehensive observability dashboards.
- Advanced benchmarking and performance optimization.

## License

Add your preferred open-source license here before publishing the project.

---

**LLM Gateway** — A unified interface for integrating, routing, monitoring, and managing multiple LLM providers.