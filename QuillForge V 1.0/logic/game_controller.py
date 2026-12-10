import json
import os
import random
from data.db_manager import DatabaseManager
from logic.ai_handler import AIHandler
import sys

class GameController:
    def __init__(self):
        self.db = DatabaseManager()
        self.ai = AIHandler()
        self.active_contract = None
        
        # Check if running as PyInstaller executable or normal python
        if hasattr(sys, '_MEIPASS'):
            base_dir = sys._MEIPASS
        else:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

        prompts_path = os.path.join(base_dir, "data", "prompts.json")
        publishers_path = os.path.join(base_dir, "data", "publishers.json")

        with open(prompts_path, "r", encoding="utf-8") as f:
            self.prompts = json.load(f)

        with open(publishers_path, "r", encoding="utf-8") as f:
            self.publishers = json.load(f)

        # Tiered Community Projects Catalog
        self.community_projects = [
            # TIER 1: Grassroots
            {
                "id": "proj_library",
                "tier": 1,
                "name": "Town Library Renovation",
                "goal": 500,
                "title": "Patron of Letters",
                "prereqs": [],
                "perk_desc": "Buff: +10% Pay on Cozy & Historical jobs.",
                "description": "Fund the expansion of the public archive. A well-read community respects skilled writers."
            },
            {
                "id": "proj_cafe",
                "tier": 1,
                "name": "Writers' Coffee House",
                "goal": 750,
                "title": "Caffeine Scribe",
                "prereqs": [],
                "perk_desc": "Buff: +10% Pay on Sci-Fi & Cyberpunk jobs.",
                "description": "Establish a cozy late-night hub equipped with fast Wi-Fi and strong espresso for tech & sci-fi authors."
            },
            {
                "id": "proj_newspaper",
                "tier": 1,
                "name": "Local Gazette Revival",
                "goal": 1000,
                "title": "Investigative Reporter",
                "prereqs": [],
                "perk_desc": "Unlock: Adds 1 extra contract choice to the Job Board.",
                "description": "Save the town newspaper from bankruptcy to give local writers consistent daily column work."
            },

            # TIER 2: Regional Industry
            {
                "id": "proj_press",
                "tier": 2,
                "name": "Indie Co-op Printing Press",
                "goal": 1800,
                "title": "Print Tycoon",
                "prereqs": ["proj_library", "proj_newspaper"],
                "perk_desc": "Buff: +20 Royalty Coins per job. Unlock: Contract Reroll Button.",
                "description": "Help local authors self-publish physical zines and manuscripts."
            },
            {
                "id": "proj_workshop",
                "tier": 2,
                "name": "Youth Writers Guild Workshop",
                "goal": 2500,
                "title": "Guild Master",
                "prereqs": ["proj_library"],
                "perk_desc": "Buff: +0.15x Score Multiplier. Unlock: Elite Tier Publishers.",
                "description": "Sponsor creative writing scholarships for aspiring young authors."
            },
            {
                "id": "proj_archive",
                "tier": 2,
                "name": "Digital Folklore Preservation",
                "goal": 3200,
                "title": "Mythos Archivist",
                "prereqs": ["proj_cafe"],
                "perk_desc": "Buff: +10% Pay on Fantasy jobs.",
                "description": "Create an open digital vault of ancient legends, oral histories, and high-fantasy lore."
            },

            # TIER 3: National Acclaim
            {
                "id": "proj_sanctuary",
                "tier": 3,
                "name": "Mountain Writers' Sanctuary",
                "goal": 5000,
                "title": "Literary Legend",
                "prereqs": ["proj_press", "proj_workshop"],
                "perk_desc": "Buff: +200 Max Words Cap across all contracts.",
                "description": "Build a quiet retreat center in the woods for high-tier freelancers to craft epic works."
            },
            {
                "id": "proj_journal",
                "tier": 3,
                "name": "Literary Quarterly Syndicate",
                "goal": 6500,
                "title": "Chief Editor",
                "prereqs": ["proj_press"],
                "perk_desc": "Buff: +0.25x Publisher Specialty Alignment Bonus.",
                "description": "Launch a nationally recognized literary journal that highlights specialized genre storytelling."
            },
            {
                "id": "proj_festival",
                "tier": 3,
                "name": "Annual Quill Festival",
                "goal": 8500,
                "title": "Festival Host",
                "prereqs": ["proj_workshop", "proj_archive"],
                "perk_desc": "Buff: +30 Additional Royalty Coins per completed submission.",
                "description": "Organize a massive conventions featuring book signings, panels, and networking events."
            },

            # TIER 4: Legendary Legacy
            {
                "id": "proj_publishing_house",
                "tier": 4,
                "name": "Player-Owned Publishing House",
                "goal": 12000,
                "title": "Media Mogul",
                "prereqs": ["proj_sanctuary", "proj_journal"],
                "perk_desc": "Buff: Permanent +20% Payout on ALL contracts.",
                "description": "Incorporate your own publishing firm to sign authors and command top industry rates."
            },
            {
                "id": "proj_endowment",
                "tier": 4,
                "name": "National Arts Endowment Fund",
                "goal": 18000,
                "title": "Grand Benefactor",
                "prereqs": ["proj_festival"],
                "perk_desc": "Buff: +0.30x Multiplier to all manuscript evaluations.",
                "description": "Establish a perpetual fund that guarantees grant support for creative projects nationwide."
            },
            {
                "id": "proj_monument",
                "tier": 4,
                "name": "Grand Hall of Literature",
                "goal": 25000,
                "title": "Immortal Wordsmith",
                "prereqs": ["proj_publishing_house", "proj_endowment"],
                "perk_desc": "Reward: Game Mastery Seal & Permanent Max Multipliers.",
                "description": "Erect a magnificent monument celebrating classic literature and your legacy as a master writer."
            }
        ]

    def is_project_completed(self, project_id: str) -> bool:
        proj = next((p for p in self.community_projects if p["id"] == project_id), None)
        if not proj:
            return False
        return self.db.get_project_investment(project_id) >= proj["goal"]

    def is_project_unlocked(self, project_id: str) -> tuple[bool, str]:
        """Checks if all prerequisite projects are completed."""
        proj = next((p for p in self.community_projects if p["id"] == project_id), None)
        if not proj:
            return False, "Unknown project."

        prereqs = proj.get("prereqs", [])
        missing = []

        for req_id in prereqs:
            if not self.is_project_completed(req_id):
                req_proj = next((p for p in self.community_projects if p["id"] == req_id), None)
                req_name = req_proj["name"] if req_proj else req_id
                missing.append(req_name)

        if missing:
            return False, f"Locked! Complete prerequisites first: {', '.join(missing)}"

        return True, "Unlocked"

    def get_active_titles(self) -> list[str]:
        titles = []
        for proj in self.community_projects:
            if self.is_project_completed(proj["id"]):
                titles.append(proj["title"])
        return titles

    def generate_contracts(self):
        contracts = []
        available_pubs = self.publishers

        # Lock Elite publishers until Youth Workshop is completed
        if not self.is_project_completed("proj_workshop"):
            available_pubs = [p for p in self.publishers if p.get("tier") != "Elite"]

        # Gazette perk adds +1 extra contract option
        num_contracts = 5 if self.is_project_completed("proj_newspaper") else 4
        sampled_publishers = random.sample(available_pubs, min(num_contracts, len(available_pubs)))

        for pub in sampled_publishers:
            specialties = pub.get("specialties", [])
            matching_prompts = [p for p in self.prompts if p.get("genre") in specialties]
            selected_prompt = random.choice(matching_prompts) if matching_prompts else random.choice(self.prompts)
            
            base_pay = int(random.randint(90, 220) * pub["pay_multiplier"])

            # Genre Pay Buffs
            genre = selected_prompt.get("genre")
            if self.is_project_completed("proj_library") and genre in ["Cozy", "Historical"]:
                base_pay = int(base_pay * 1.10)
            if self.is_project_completed("proj_cafe") and genre in ["Sci-Fi", "Cyberpunk"]:
                base_pay = int(base_pay * 1.10)
            if self.is_project_completed("proj_archive") and genre == "Fantasy":
                base_pay = int(base_pay * 1.10)
            if self.is_project_completed("proj_publishing_house"):
                base_pay = int(base_pay * 1.20)

            contracts.append({
                "publisher": pub,
                "prompt": selected_prompt,
                "base_pay": base_pay
            })
        return contracts

    def accept_contract(self, contract):
        self.active_contract = contract

    def process_submission(self, manuscript_text):
        if not self.active_contract:
            return False, "No active contract selected!"

        pub = self.active_contract["publisher"]
        prompt_data = self.active_contract["prompt"]

        # Apply Mountain Sanctuary Buff (+200 max words)
        if self.is_project_completed("proj_sanctuary"):
            rules = prompt_data.get("rules", {})
            rules["max_words"] = rules.get("max_words", 1000) + 200

        multiplier, feedback, flavor = self.ai.evaluate_manuscript(
            manuscript_text,
            prompt_data,
            pub
        )

        if multiplier == 0.0:
            payout = 0
            result_msg = f"Earned 0 Coins!\n\n⚠️ {feedback}"
        else:
            # Multiplier Buffs
            if self.is_project_completed("proj_workshop"):
                multiplier = round(multiplier + 0.15, 2)
            if self.is_project_completed("proj_endowment"):
                multiplier = round(multiplier + 0.30, 2)

            payout = int(self.active_contract["base_pay"] * multiplier)

            # Passive Royalty Bonuses
            royalties = 0
            if self.is_project_completed("proj_press"):
                royalties += 20
            if self.is_project_completed("proj_festival"):
                royalties += 30

            if royalties > 0:
                payout += royalties
                royalty_text = f" (Includes +{royalties} Royalty Coins!)"
            else:
                royalty_text = ""

            result_msg = f"Earned {payout} Coins! (Multiplier: {multiplier}x){royalty_text}\n✨ {flavor}\n\nAgent Feedback: {feedback}"
            self.db.log_submission(pub["name"], prompt_data["topic"], payout, multiplier, feedback)

        self.db.update_wallet(payout)
        self.active_contract = None

        return True, result_msg

    def fund_project(self, project_id: str, amount: int) -> tuple[bool, str]:
        proj = next((p for p in self.community_projects if p["id"] == project_id), None)
        if not proj:
            return False, "Project not found."

        unlocked, reason = self.is_project_unlocked(project_id)
        if not unlocked:
            return False, reason

        current_inv = self.db.get_project_investment(project_id)
        remaining = proj["goal"] - current_inv

        if remaining <= 0:
            return False, "This project is already fully funded!"

        actual_amount = min(amount, remaining)
        success = self.db.invest_in_project(project_id, actual_amount)
        if not success:
            return False, "Insufficient coins in your wallet!"

        new_total = current_inv + actual_amount
        if new_total >= proj["goal"]:
            return True, f"🎉 UNLOCKED PERK & TITLE: You earned '{proj['title']}' and completed {proj['name']}!"
        
        return True, f"Successfully invested {actual_amount} Coins into {proj['name']}!"

    # --- DEBUG METHODS ---
    def debug_add_funds(self, amount: int = 10000) -> str:
        """Instantly adds funds to the player's wallet."""
        self.db.update_wallet(amount)
        return f"Debug: Added {amount} Coins to wallet."

    def debug_reset_database(self) -> str:
        """Wipes the database and re-initializes it."""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DROP TABLE IF EXISTS wallet")
            cursor.execute("DROP TABLE IF EXISTS submission_history")
            # If you have a community investments table, drop it here as well
            # cursor.execute("DROP TABLE IF EXISTS project_investments") 
            conn.commit()
        self.db.init_db()
        return "Debug: Database completely reset."

    def debug_generate_perfect_text(self) -> str:
        """Generates a block of text containing active contract keywords to bypass manual typing."""
        if not self.active_contract:
            return "Debug: No active contract to generate text for."
        
        prompt_data = self.active_contract["prompt"]
        rules = prompt_data.get("rules", {})
        min_words = rules.get("min_words", 20)
        
        boost_kw = rules.get("boost_keywords", ["debug", "test", "demo"])
        if not boost_kw:
            boost_kw = ["debug", "words"]
            
        filler_sentence = " ".join(boost_kw) + " "
        target_length = min_words + 10
        
        generated_text = "Debug Auto-Fill Mode Activated. " + (filler_sentence * (target_length // len(boost_kw) + 1))
        
        # Add 70% unique gibberish to guarantee the vocabulary bonus triggers
        unique_filler = " ".join([f"uniqueWord{i}" for i in range(target_length)])
        generated_text += " " + unique_filler
        
        return generated_text