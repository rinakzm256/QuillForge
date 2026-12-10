import random
import re

class AIHandler:
    def __init__(self):
        self.feedback_bank = {
            "high": [
                "Outstanding narrative depth! You hit every single style objective flawlessly.",
                "Immaculate execution! The client highlighted your attention to the specific brief.",
                "Top-tier work! All style objectives and bonus parameters were satisfied.",
                "The editorial board was thrilled by your alignment with all contract targets!"
            ],
            "medium": [
                "Solid draft! Hits the primary brief, though hitting more style objectives would boost pay.",
                "Accepted! Good coverage of the required brief with solid pacing.",
                "Decent submission. You met the core criteria, but left some bonus incentives on the table."
            ],
            "low": [
                "Barely accepted. Satisfies the basic prompt match, but missed most style objectives.",
                "The client accepted the draft, but noted a lack of target keyword detail."
            ]
        }

    def evaluate_manuscript(self, text: str, job: dict, publisher: dict) -> tuple[float, str, str]:
        # Use regex to strip punctuation for accurate unique word counting
        clean_words = re.findall(r'\b\w+\b', text.lower())
        word_count = len(clean_words)
        text_lower = text.lower()
        rules = job.get("rules", {})

        # --- Rule 1: Word Count Target Bounds ---
        min_words = rules.get("min_words", publisher.get("min_words", 20))
        max_words = rules.get("max_words", 1000)

        if word_count < min_words:
            return 0.0, f"Submission Rejected: Below this job's minimum requirement of {min_words} words.", ""
        if word_count > max_words:
            return 0.0, f"Submission Rejected: Exceeds the client's maximum word cap of {max_words} words.", ""

        # --- Rule 2: Generous Keyword Relevance Check ---
        boost_kw = rules.get("boost_keywords", [])
        penalty_kw = rules.get("penalty_keywords", [])
        min_score = rules.get("min_relevance_score", 1)

        matched_boost = [kw for kw in boost_kw if kw.lower() in text_lower]
        matched_penalty = [kw for kw in penalty_kw if kw.lower() in text_lower]

        relevance_score = len(matched_boost)

        if boost_kw and relevance_score < min_score:
            return 0.0, f"Submission Rejected: Text lacks sufficient relevance to the prompt brief.", ""

        # --- Rule 3: Dynamic Score Calculation ---
        score = 1.0

        # Pacing Sweet-Spot Bonus
        range_mid = (min_words + max_words) / 2
        if abs(word_count - range_mid) <= (max_words - min_words) * 0.25:
            score += 0.2

        # Diminishing Returns on Boost Keywords
        for kw in matched_boost:
            occurrences = text_lower.count(kw.lower())
            if occurrences == 1:
                score += 0.15
            elif occurrences >= 2:
                score += 0.20

        # Apply soft deductions
        score -= len(matched_penalty) * 0.10

        # Publisher Specialty Bonus
        if job.get("genre") in publisher.get("specialties", []):
            score += 0.25

        # Background Vocabulary Diversity Bonus (Hidden from player)
        if word_count > 0:
            unique_words = set(clean_words)
            vocab_ratio = len(unique_words) / word_count
            
            if vocab_ratio >= 0.70:
                score += 0.25
            elif vocab_ratio >= 0.55:
                score += 0.10

        final_multiplier = round(score * publisher.get("strictness", 1.0), 2)
        final_multiplier = min(max(final_multiplier, 1.0), 2.5)

        # --- Rule 4: Select Feedback & Flavor ---
        if final_multiplier >= 1.7:
            feedback = random.choice(self.feedback_bank["high"])
            flavor = "The client included a generous performance bonus for meeting multiple style objectives!"
        elif final_multiplier >= 1.3:
            feedback = random.choice(self.feedback_bank["medium"])
            flavor = "A modest performance bonus was added to your payout."
        else:
            feedback = random.choice(self.feedback_bank["low"])
            flavor = "Standard payout processed."

        if matched_penalty:
            feedback += f" (Note: Client flagged slightly out-of-place terms: {', '.join(matched_penalty)})"

        return final_multiplier, feedback, flavor