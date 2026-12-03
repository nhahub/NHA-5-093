"""Fixed synthetic answers and expected bands for comparing interviewers."""

SCORE_BANDS = {"weak": (0, 49), "adequate": (50, 79), "strong": (80, 100)}
NEAR_PERFECT_SCORE = 95

# Each topic starts with a plausible weak answer and ends with a complete one.
ANSWERS = {
    "bug-report": {
        "weak": "I'd raise a critical ticket saying login is broken after the latest release. I'd assign it to the authentication team and attach a screenshot. They can ask me for steps if they need them.",
        "adequate": "On staging build 4.8.2 in Firefox on Windows 11, open Sign in, enter a valid QA account's email and password, and submit. The dashboard should open. The form stays open and displays Access denied.",
        "strong": "Title: Valid QA account cannot sign in on staging build 4.8.2. Environment: Firefox on Windows 11. Open Sign in, enter a valid QA account's email and password, and submit. Expected: the dashboard opens. Actual: the form stays open and displays Access denied. It reproduced on four of four attempts. I'd attach a screenshot with account details redacted. The reproduction rate and exact error help triage a repeatable sign-in failure and give another tester a setup to compare.",
    },
    "boundaries": {
        "weak": "For the lower boundary, reject 17 and 18, then accept 19. For the upper boundary, accept 64 and 65, then reject 66. I would use the same steps for each check.",
        "adequate": "At the lower limit I expect 17 to be rejected and 18 to be accepted. At the upper limit I expect 65 to be accepted and 66 to be rejected.",
        "strong": "Lower limit: 17 rejects, 18 accepts, and 19 accepts. Upper limit: 64 accepts, 65 accepts, and 66 rejects. Testing the closest value on either side and the exact limit catches off-by-one rules that reject an inclusive endpoint or accept an adjacent value outside the range.",
    },
    "defect-priority": {
        "weak": "I'd put the subheading first because it affects more visitors and we can fix it in minutes. I'd schedule the checkout issue below it until we know the exact revenue impact.",
        "adequate": "Fix the checkout blocker first because affected users cannot place orders. Schedule the alignment issue second because customers can still buy despite it. Check how often checkout fails on each payment method.",
        "strong": "Fix checkout first because failed orders block purchases. Schedule the misaligned subheading second because it leaves checkout usable. Checkout has high severity when triggered. To determine urgency, measure the failure rate by platform and payment method, and verify whether affected users can complete the order with another supported method. A widespread failure without a workaround needs immediate action. A narrow failure with a verified workaround can be scheduled after other urgent fixes.",
    },
}
