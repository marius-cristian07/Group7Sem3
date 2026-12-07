FROM python:3.13.7-slim@sha256:5f55cdf0c5d9dc1a415637a5ccc4a9e18663ad203673173b8cda8f8dcacef689

WORKDIR /opt/wifi2ble
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY vendor/LICENSE ./LICENSE
COPY vendor/simulator/ ./simulator/
COPY vendor/data/desks_state.json fixtures/desks_state.json
COPY start.py ./start.py
RUN mkdir config data

EXPOSE 8000
STOPSIGNAL SIGINT
# writes the api key file the simulator reads then starts it through the start script
# which fixes the desk ids and sets the error chances
ENTRYPOINT ["sh", "-ec", "python -c 'import json, os; json.dump([os.environ[\"SIMULATOR_API_KEY\"]], open(\"config/api_keys.json\", \"w\"))' && exec python start.py \"$@\"", "simulator"]
CMD ["--host", "0.0.0.0", "--port", "8000", "--desks", "7", "--speed", "1", "--no-user-simulation"]
