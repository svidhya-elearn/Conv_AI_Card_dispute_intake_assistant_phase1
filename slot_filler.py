import re


class SlotFiller:
    # Keep the existing category codes so stored dispute records remain compatible.
    REASONS = {
        "unauthorized": [
            "unauthorized", "not mine", "didn't make", "did not make", "fraud",
            "without my permission", "don't recognize", "do not recognize"
        ],
        "duplicate": ["duplicate", "charged twice", "double charged"],
        "wrong_amount": [
            "wrong amount", "incorrect amount", "amount is wrong", "overcharged"
        ],
        "refund_not_received": [
            "refund not received", "refund hasn't arrived", "refund has not arrived",
            "refund not credited", "refund hasn't been credited",
            "refund has not been credited", "refund hasn't been received",
            "refund has not been received", "not received my refund",
            "not received the refund", "haven't received my refund",
            "have not received my refund", "not refunded",
            "money back not received", "money has not been returned",
            "refund is missing", "refund missing"
        ],
        "goods_not_received": [
            "goods/services not received", "goods not received", "service not received",
            "services not received", "never received", "not delivered",
            "goods or services were not received", "goods or services not received",
            "goods were not received", "services were not received",
            "service was not received"
        ],
    }

    LABELS = {
        "unauthorized": "Unauthorized transaction",
        "duplicate": "Duplicate charge",
        "wrong_amount": "Wrong amount",
        "goods_not_received": "Goods/services not received",
        "refund_not_received": "Refund not received",
    }

    @staticmethod
    def _normalize(value):
        """Normalize text and phrases consistently before matching."""
        value = (value or "").lower().strip()
        # Treat straight and curly apostrophes consistently. Keeping the
        # apostrophe as a separator makes "don't" normalize to "don t".
        value = value.replace("’", "'").replace("‘", "'")
        value = re.sub(r"[^a-z0-9]+", " ", value)
        return re.sub(r"\s+", " ", value).strip()

    @classmethod
    def _contains_phrase(cls, value, phrase):
        normalized_phrase = cls._normalize(phrase)
        if not normalized_phrase:
            return False
        # Padding with spaces enforces whole-phrase matching and avoids
        # accidental matches inside longer words.
        return f" {normalized_phrase} " in f" {value} "

    def extract_reason(self, text):
        value = self._normalize(text)
        if not value:
            return None

        # Specific refund phrases only. A bare mention of "refund" is not
        # enough to conclude that the refund was not received.
        if any(
            self._contains_phrase(value, phrase)
            for phrase in self.REASONS["refund_not_received"]
        ):
            return "refund_not_received"

        if any(
            self._contains_phrase(value, phrase)
            for phrase in self.REASONS["goods_not_received"]
        ):
            return "goods_not_received"

        for reason in ("unauthorized", "duplicate", "wrong_amount"):
            if any(
                self._contains_phrase(value, phrase)
                for phrase in self.REASONS[reason]
            ):
                return reason
        return None

    def extract_details(self, text):
        value = (text or "").strip()
        return value if value else None

    def display_reason(self, reason):
        return self.LABELS.get(reason, (reason or "").replace("_", " ").title())

    def available_categories(self):
        return list(self.LABELS.items())
