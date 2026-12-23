# The helpdesk as an AgentCore Runtime container (ARM64, port 8080).
# Build from the repository root: docker build -f deploy/agentcore/Dockerfile .
FROM public.ecr.aws/docker/library/python:3.12-slim

WORKDIR /app
COPY requirements.txt requirements-agentcore.txt ./
RUN pip install --no-cache-dir -r requirements-agentcore.txt

COPY pyproject.toml ./
COPY src ./src
COPY sample-data ./sample-data
# Editable, as in a local install: the code finds sample-data/ next to src/.
RUN pip install --no-cache-dir --no-deps -e . && useradd --uid 1000 --create-home helpdesk

# The uid the stack's EFS access point uses.
USER 1000
ENV PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python", "-m", "helpdesk.adapters.agentcore"]
