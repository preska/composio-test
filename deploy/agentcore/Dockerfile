# The helpdesk as an AgentCore Runtime container (ARM64, port 8080).
# Build from the repository root: docker build -f deploy/agentcore/Dockerfile .
FROM public.ecr.aws/docker/library/python:3.12-slim

WORKDIR /app
COPY requirements.txt requirements-agentcore.txt ./
RUN pip install --no-cache-dir -r requirements-agentcore.txt

# Amazon's certificate authorities for RDS, to verify the database server.
ADD https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem ./rds-ca.pem

COPY pyproject.toml ./
COPY src ./src
COPY sample-data ./sample-data
# Editable, as in a local install: the code finds sample-data/ next to src/.
# Readable by any user: Lambda runs this image as its own.
RUN pip install --no-cache-dir --no-deps -e . && chmod -R a+rX /app && useradd --uid 1000 --create-home helpdesk

USER 1000
ENV PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python", "-m", "helpdesk.adapters.agentcore"]
