import pytest
from structlog.testing import capture_logs

from evra.modelstore import load_voices
from evra.paths import resolve_paths
from evra.speech.spoken import spoken
from evra.workers.supervisor import Worker
from evra.workers.tts import TtsClient
from tests.conftest import requires_models
from tests.unit.workers.fake_handlers import checksum

CATALOG = load_voices()


def fake_worker() -> Worker:
    return Worker("tts-test", "tests.unit.workers.fake_handlers:fake_tts")


def test_client_sends_spoken_words_and_rebuilds_samples() -> None:
    client = TtsClient(fake_worker())
    text = "**Revenue** was $5 [1]."
    assert spoken(text) != text
    try:
        client.warm_up()
        with capture_logs() as logs:
            speech = client.say(text, "voice-2")
        assert speech.sample_rate == 24_000
        assert speech.samples.dtype == "int16"
        assert speech.samples.tolist() == [checksum(spoken(text)), checksum("voice-2"), -1]
        assert speech.retries == 2
        assert logs == [
            {"event": "speech_retried", "log_level": "info", "tries": 3, "seconds": 0.0}
        ]
    finally:
        client.stop()


def test_nothing_to_say_never_reaches_the_worker() -> None:
    worker = fake_worker()
    speech = TtsClient(worker).say("...", "voice-1")
    assert len(speech.samples) == 0 and speech.sample_rate == 24_000
    assert not worker.alive


@requires_models(*(spec.id for spec in CATALOG.specs))
def test_real_voice_in_a_worker_process_prints_nothing(capfd: pytest.CaptureFixture[str]) -> None:
    client = TtsClient.for_models(resolve_paths().models_dir, CATALOG)
    try:
        client.warm_up()
        speech = client.say("Hello there.", CATALOG.voices[0].id)
        assert speech.sample_rate == 24_000 and len(speech.samples) > 0
    finally:
        client.stop()
    assert capfd.readouterr() == ("", "")  # the engine must never print what it is saying
