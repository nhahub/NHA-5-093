"""Synthetic answers with bands assigned from the V3 question requirements."""

CALIBRATION_CASES = (
    (
        "v3-bug-report", "weak",
        "I'd submit a ticket that says sign-in is broken. The developers can find their own steps and decide what was supposed to happen.",
    ),
    (
        "v3-bug-report", "adequate",
        "On build 2.4.1 in Chrome 132 on Windows 11, open Sign in, enter a valid test account's email and password, "
        "and select Sign in. I expected the dashboard to open. The form stayed open and showed 'Unable to sign in'.",
    ),
    (
        "v3-bug-report", "strong",
        "Title: Valid test account cannot sign in on build 2.4.1. Environment: the staging web app, Chrome 132, and Windows 11. "
        "Open Sign in, enter the active test account's valid credentials, and select Sign in. Expected: the dashboard opens. "
        "Actual: the form stays open and shows 'Unable to sign in'. The failure occurred on all five attempts. Attach a screenshot "
        "with the email and any sensitive data redacted. The exact error and reproduction rate help triage whether this is a "
        "repeatable failure in the sign-in flow, and the recorded setup gives another tester the same conditions for comparison.",
    ),
    (
        "v3-boundaries", "weak",
        "I would enter 18 and 65 and expect both to be rejected because the values must be strictly between the limits.",
    ),
    (
        "v3-boundaries", "adequate",
        "I would test 17, 18, 65, and 66. Accept 18 and 65. Reject 17 and 66.",
    ),
    (
        "v3-boundaries", "strong",
        "Lower limit: reject 17, accept 18, and accept 19. Upper limit: accept 64, accept 65, and reject 66. "
        "A check immediately below, at, and immediately above each limit catches an off-by-one comparison such as rejecting "
        "the endpoint or accepting an age just outside the allowed range.",
    ),
    (
        "v3-defect-priority", "weak",
        "Fix the misaligned subheading first because customers can see it right away. Checkout can wait if it takes longer to fix.",
    ),
    (
        "v3-defect-priority", "adequate",
        "Fix the checkout blocker first because customers cannot place their orders. Fix the subheading alignment second because "
        "it leaves the purchase flow usable. I'd measure how often checkout fails on each payment method.",
    ),
    (
        "v3-defect-priority", "strong",
        "Prioritize the checkout blocker first because affected customers cannot place orders. Schedule the misaligned subheading "
        "second because it changes presentation without preventing purchase. Checkout is severe whenever it fails, but scheduling "
        "urgency depends on scope and mitigation. I'd measure the failure rate by payment method and platform and verify whether "
        "affected customers can actually finish an order with another supported payment method. A widespread failure with no "
        "practical workaround needs immediate attention. A narrow issue with a verified alternative is less urgent and can be "
        "scheduled after other time-sensitive fixes.",
    ),
)
