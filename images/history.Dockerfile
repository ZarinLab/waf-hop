FROM alpine:3.24.4@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf
RUN apk upgrade --no-cache && apk add --no-cache python3 age aws-cli ca-certificates
COPY tools/learning.py /opt/history/learning.py
USER 10002:10002
ENTRYPOINT ["python3", "-I", "-B", "/opt/history/learning.py"]
