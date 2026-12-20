# Optional laboratory, not part of the production Telnet container.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends asterisk && rm -rf /var/lib/apt/lists/*
# Supply private PJSIP config and generated WAV files at runtime.
CMD ["asterisk","-f","-U","asterisk","-G","asterisk"]
