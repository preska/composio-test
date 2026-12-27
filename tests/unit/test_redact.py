"""What the model receives: masked personal details, no sender identity."""

from helpdesk.gateway.redact import redact


def test_personal_details_are_masked():
    out = redact(
        "I moved to 12 Test Street, Portland, OR 97201. New account 1234 5678 90, "
        "call (415) 555-0134 or mail arjun.p@northwind.com"
    )
    assert out == (
        "I moved to [street address]. New account [account number], call [phone number] or mail [email]"
    )


def test_ordinary_numbers_are_kept():
    text = "My start date was 2026-03-01, I have 20 PTO days, ticket #4521, manager E1006"
    assert redact(text) == text


def test_the_model_sees_no_name_title_or_location():
    from support import mk

    from helpdesk.gateway.model_classifier import model_classify

    seen = []

    class Recorder:
        def chat(self, messages, **kw):
            from helpdesk.llm import ChatResult

            seen.append(messages)
            return ChatResult({"content": '{"category": "address_change", "sensitive": false, "reason": ""}'}, 0, 0, 0, True)

    env = mk("I moved. My new home address is 12 Test Street, Portland, OR 97201.")
    model_classify(env, Recorder())
    sent = str(seen)
    for value in (env.employee["first_name"], env.employee["last_name"], env.employee["title"], "Test Street"):
        assert value not in sent
