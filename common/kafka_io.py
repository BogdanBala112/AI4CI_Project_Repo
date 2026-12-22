"""Thin wrappers around confluent-kafka so services don't repeat connection code."""
from __future__ import annotations

import json
from typing import Iterator

from .config import env


def make_producer():
    from confluent_kafka import Producer  # imported lazily so --dry-run works without Kafka

    return Producer({"bootstrap.servers": env("KAFKA_BOOTSTRAP", "localhost:9092")})


def send(producer, topic: str, key: str, payload: str) -> None:
    producer.produce(topic, key=key.encode(), value=payload.encode())
    producer.poll(0)


def consume(topics: list[str], group_id: str, from_beginning: bool = False) -> Iterator[tuple[str, dict]]:
    """Yield (topic, decoded JSON) for every message. Ctrl+C to stop."""
    from confluent_kafka import Consumer

    consumer = Consumer({
        "bootstrap.servers": env("KAFKA_BOOTSTRAP", "localhost:9092"),
        "group.id": group_id,
        "auto.offset.reset": "earliest" if from_beginning else "latest",
    })
    consumer.subscribe(topics)
    try:
        while True:
            msg = consumer.poll(1.0)
            if msg is None:
                continue
            if msg.error():
                print(f"[kafka] {msg.error()}")
                continue
            try:
                yield msg.topic(), json.loads(msg.value())
            except json.JSONDecodeError:
                yield msg.topic(), {"_raw": msg.value().decode(errors="replace")}
    finally:
        consumer.close()
