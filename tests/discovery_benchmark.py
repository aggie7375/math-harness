"""Compare the same ordered lead stream across checkouts without network or models."""

import json

from tests import test_pursuit as auto


class Stream(auto.Automatic):
    def agent(self, prompt, schema, *args, **kwargs):
        if "Your assigned role is assessor." in prompt:
            data = json.loads(prompt.split("Input data\n")[-1])
            self.ratings.append([self.scores[c["identity"]] for c in data["leads"]])
        return super().agent(prompt, schema, *args, **kwargs)


def probe():
    c = Stream()
    c.setUp()
    try:
        c.scores = {"a": 58, "b": 48, "c": 46, "d": 24}
        c.batches = [
            auto.scout(
                dict(
                    auto.lead(k),
                    title=f"Question {k}",
                    primary=f"https://example.org/question/{k}",
                    field="algebra",
                    keywords=f"finite sums, polynomial {k}",
                    authors="Sample",
                    tractability="Check the parity obstruction",
                    partial_results="One case remains",
                )
            )
            for k in c.scores
        ]
        c.launch("auto", "economy", "--discovery-rounds", "4")
        roles = [role for role, _ in c.calls]
        folder = c.home / "auto"
        return dict(
            scouts=roles.count("scout"),
            assessments=roles.count("assessor"),
            batches=[
                len(inputs["leads"]) for role, inputs in c.calls if role == "assessor"
            ],
            lead_screens=len(list(folder.glob("lead-*.json"))),
            reviews=roles.count("priority"),
            selected=c.read("status")["selection"]["identity"],
            workers=roles.count("worker"),
            status=c.read("status")["status"],
        )
    finally:
        c.doCleanups()


if __name__ == "__main__":
    print(json.dumps(probe(), indent=2))
