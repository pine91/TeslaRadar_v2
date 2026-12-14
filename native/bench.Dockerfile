FROM python:3.12-slim AS builder
RUN apt-get update && apt-get install -y --no-install-recommends g++ && rm -rf /var/lib/apt/lists/*
COPY native/quotes.cpp /src/quotes.cpp
RUN g++ -std=c++17 -Wall -Wextra -Werror -O3 -o /quote-worker /src/quotes.cpp

FROM python:3.12-slim
WORKDIR /lab
COPY --from=builder /quote-worker /lab/quote-worker
COPY replay /lab/replay
USER 65534:65534
ENTRYPOINT ["python", "-B", "-m", "replay.benchmark", "/lab/quote-worker"]
