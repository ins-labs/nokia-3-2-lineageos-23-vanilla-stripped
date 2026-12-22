"""Per-party ref layout (§15.9, Moos: replace, no dual shape).

The party is the first path segment, so the write ACL is a prefix rule and the
ref name itself says who may write it:

    refs/heads/ins/announce/<run>    owner      announce.jsonl
    refs/heads/moos/ack/<run>        log agent  ack.jsonl
    refs/heads/moos/verdict/<run>    log agent  alerts.jsonl, verdict.json
    refs/heads/ins/halt/<run>        owner      halt.jsonl
    refs/heads/ins/halt-ready/<run>  owner      halt-ready.json   (the handover record)
    refs/heads/logs/<run>/<source>   owner      <source>.log      (§15.6, unchanged)

Exactly four attempt refs plus the eight log branches. No party ever writes
another party's ref.
"""


class Layout:
    def __init__(self, cfg):
        self.run = cfg["run"]
        self.owner = cfg.get("owner_party", "ins")
        self.log_agent = cfg.get("log_agent_party", "moos")

    @property
    def announce(self):
        return f"{self.owner}/announce/{self.run}"

    @property
    def ack(self):
        return f"{self.log_agent}/ack/{self.run}"

    @property
    def verdict(self):
        return f"{self.log_agent}/verdict/{self.run}"

    @property
    def halt(self):
        return f"{self.owner}/halt/{self.run}"

    @property
    def halt_ready(self):
        """The handover: the owner's record that grading was handed to the other party.

        Written once, by the owner, after the eight log branches exist.  The
        grader polls it; the lane holds no key to the grader's refs.
        """
        return f"{self.owner}/halt-ready/{self.run}"

    def refs(self):
        return sorted([self.announce, self.ack, self.verdict, self.halt, self.halt_ready])

    def files(self, ref):
        short = ref.split("/", 1)[0]
        if ref == self.announce:
            return {"announce.jsonl"}
        if ref == self.ack:
            return {"ack.jsonl"}
        if ref == self.verdict:
            return {"alerts.jsonl", "verdict.json"}
        if ref == self.halt:
            return {"halt.jsonl"}
        if ref == self.halt_ready:
            return {"halt-ready.json"}
        return set()
