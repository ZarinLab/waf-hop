FROM alpine:3.25.1@sha256:deacde40308b959536d03736c06b3d40e090189155a25fe244ec5c606cf9dc2e
RUN apk upgrade --no-cache && apk add --no-cache python3 age aws-cli ca-certificates
COPY tools/learning.py /opt/history/learning.py
USER 10002:10002
ENTRYPOINT ["python3", "-I", "-B", "/opt/history/learning.py"]
