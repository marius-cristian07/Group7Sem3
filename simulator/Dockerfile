FROM python:3.13.7-slim@sha256:5f55cdf0c5d9dc1a415637a5ccc4a9e18663ad203673173b8cda8f8dcacef689

WORKDIR /opt/wifi2ble
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY vendor/LICENSE ./LICENSE
COPY vendor/simulator/ ./simulator/
COPY vendor/data/desks_state.json fixtures/desks_state.json
RUN mkdir config data

EXPOSE 8000
STOPSIGNAL SIGINT
# The simulator reads its keys from config/api_keys.json: write it from SIMULATOR_API_KEY at start.
ENTRYPOINT ["sh", "-ec", "python -c 'import json, os; json.dump([os.environ[\"SIMULATOR_API_KEY\"]], open(\"config/api_keys.json\", \"w\"))' && exec python simulator/main.py \"$@\"", "simulator"]
CMD ["--host", "0.0.0.0", "--port", "8000", "--desks", "7", "--speed", "1", "--no-user-simulation", "--desk-collision-chance", "0", "--desk-poweroff-chance", "0"]
