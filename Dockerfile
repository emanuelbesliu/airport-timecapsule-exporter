FROM python:3.12-alpine

# The NetBSD Time Capsule runs OpenSSH 5.9, so we need a real ssh client (with
# legacy algorithm support) plus sshpass for password auth.
RUN apk add --no-cache openssh-client sshpass

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY airport_tc_exporter ./airport_tc_exporter
COPY pyproject.toml README.md ./
RUN pip install --no-cache-dir .

# Drop privileges.
RUN adduser -D -u 1000 exporter
USER 1000

EXPOSE 8080

ENTRYPOINT ["python", "-m", "airport_tc_exporter"]
