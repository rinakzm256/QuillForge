import customtkinter as ctk
import re
from logic.game_controller import GameController

class MainWindow(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("QuillForge - Freelance Writing Simulator")
        self.geometry("980x700")
        
        self.gc = GameController()

        # Debug Menu Hotkeys (Global Binding)
        self.bind_all("<Control-Shift-D>", self.open_debug_menu)
        self.bind_all("<Control-Shift-d>", self.open_debug_menu)
        self.bind_all("<Control-d>", self.open_debug_menu)
        self.debug_window = None

        # Header Frame: Wallet & Active Titles
        self.header_frame = ctk.CTkFrame(self)
        self.header_frame.pack(fill="x", padx=10, pady=(10, 0))

        self.lbl_titles = ctk.CTkLabel(
            self.header_frame, 
            text="", 
            font=("Arial", 11, "italic"),
            text_color="#E5A93C"
        )
        self.lbl_titles.pack(side="left", padx=15, pady=5)

        self.lbl_wallet = ctk.CTkLabel(
            self.header_frame, 
            text="", 
            font=("Arial", 14, "bold")
        )
        self.lbl_wallet.pack(side="right", padx=15, pady=5)
        self.update_header_display()

        # Navigation Bar / Tabs
        self.tabview = ctk.CTkTabview(self)
        self.tabview.pack(fill="both", expand=True, padx=10, pady=10)

        self.tab_job_board = self.tabview.add("Job Board")
        self.tab_editor = self.tabview.add("Manuscript Editor")
        self.tab_library = self.tabview.add("Library")
        self.tab_community = self.tabview.add("Community")

        self.setup_job_board_tab()
        self.setup_editor_tab()
        self.setup_library_tab()
        self.setup_community_tab()
        self.build_job_board()

    def update_header_display(self):
        balance = self.gc.db.get_wallet_balance()
        self.lbl_wallet.configure(text=f"Wallet: {balance} Coins")
        
        titles = getattr(self.gc, "get_active_titles", lambda: [])()
        if titles:
            self.lbl_titles.configure(text=f"🏆 Titles: {' | '.join(titles)}")
        else:
            self.lbl_titles.configure(text="Novice Writer")

    # --- JOB BOARD TAB ---
    def setup_job_board_tab(self):
        self.top_board_frame = ctk.CTkFrame(self.tab_job_board, fg_color="transparent")
        self.top_board_frame.pack(fill="x", pady=5)

        self.lbl_board_title = ctk.CTkLabel(
            self.top_board_frame, 
            text="Available Freelance Contracts", 
            font=("Arial", 18, "bold")
        )
        self.lbl_board_title.pack(side="left", padx=20)

    def build_job_board(self):
        for widget in self.tab_job_board.winfo_children():
            if widget != self.top_board_frame:
                widget.destroy()

        # Assuming is_project_completed is handled in game_controller for community unlocks
        if hasattr(self.gc, "is_project_completed") and self.gc.is_project_completed("proj_press"):
            ctk.CTkButton(
                self.top_board_frame,
                text="🎲 Reroll Contracts",
                width=140,
                command=self.build_job_board
            ).pack(side="right", padx=20)

        contracts = self.gc.generate_contracts()
        for c in contracts:
            pub = c["publisher"]
            p_data = c["prompt"]
            rules = p_data.get("rules", {})

            min_w = rules.get("min_words", pub.get("min_words", 20))
            max_w = rules.get("max_words", 1000)
            
            if hasattr(self.gc, "is_project_completed") and self.gc.is_project_completed("proj_sanctuary"):
                max_w += 200

            frame = ctk.CTkFrame(self.tab_job_board)
            frame.pack(fill="x", pady=8, padx=20)

            specs = ", ".join(pub.get("specialties", []))
            tier = pub.get('tier', 'Standard')
            info_text = (
                f"[{tier}] {pub['name']} (Specialties: {specs})\n"
                f"Genre: {p_data.get('genre', 'General')} | Pay: {c['base_pay']} Coins | Target: {min_w} - {max_w} words\n"
                f"Brief: {p_data.get('topic', 'Write a story.')}"
            )

            ctk.CTkLabel(frame, text=info_text, justify="left", font=("Arial", 12)).pack(side="left", padx=15, pady=10)

            ctk.CTkButton(
                frame,
                text="Accept Contract",
                command=lambda cont=c: self.accept_contract(cont)
            ).pack(side="right", padx=15)

    # --- MANUSCRIPT EDITOR TAB ---
    def setup_editor_tab(self):
        self.lbl_contract_info = ctk.CTkLabel(
            self.tab_editor, 
            text="No active contract selected.", 
            font=("Arial", 13, "bold"),
            wraplength=800
        )
        self.lbl_contract_info.pack(pady=10)

        self.txt_manuscript = ctk.CTkTextbox(self.tab_editor, width=880, height=360)
        self.txt_manuscript.pack(pady=10)

        # Apply Paste Block
        self._disable_editor_paste()

        # Live stats tracker (Vocabulary % removed from UI)
        self.lbl_live_stats = ctk.CTkLabel(
            self.tab_editor,
            text="Words: 0",
            font=("Arial", 11, "italic"),
            text_color="#00D2FF"
        )
        self.lbl_live_stats.pack(pady=2)

        self.txt_manuscript.bind("<KeyRelease>", self._update_live_stats)

        self.btn_submit = ctk.CTkButton(
            self.tab_editor, 
            text="Submit Manuscript", 
            command=self.submit_manuscript
        )
        self.btn_submit.pack(pady=10)

        self.lbl_result = ctk.CTkLabel(
            self.tab_editor, 
            text="", 
            font=("Arial", 12),
            wraplength=800
        )
        self.lbl_result.pack(pady=5)

    def _disable_editor_paste(self):
        paste_bindings = [
            "<Control-v>", "<Control-V>",
            "<Command-v>", "<Command-V>",
            "<<Paste>>", "<Shift-Insert>", "<Button-2>"
        ]
        for binding in paste_bindings:
            self.txt_manuscript.bind(binding, lambda e: "break")

    def _update_live_stats(self, event=None):
        text = self.txt_manuscript.get("1.0", "end-1c")
        words = re.findall(r'\b\w+\b', text.lower())
        self.lbl_live_stats.configure(text=f"Words: {len(words)}")

    def accept_contract(self, contract):
        self.gc.accept_contract(contract)
        rules = contract["prompt"].get("rules", {})
        min_w = rules.get("min_words", contract["publisher"].get("min_words", 20))
        max_w = rules.get("max_words", 1000)
        
        if hasattr(self.gc, "is_project_completed") and self.gc.is_project_completed("proj_sanctuary"):
            max_w += 200

        info = (
            f"Active Contract: {contract['publisher']['name']}\n"
            f"Topic: {contract['prompt'].get('topic', 'N/A')}\n"
            f"Target Length: {min_w} to {max_w} words"
        )
        self.lbl_contract_info.configure(text=info)
        self.lbl_result.configure(text="")
        self.tabview.set("Manuscript Editor")

    def submit_manuscript(self):
        text = self.txt_manuscript.get("1.0", "end-1c")
        success, message = self.gc.process_submission(text)

        self.lbl_result.configure(text=message)
        self.update_header_display()

        if success and "Submission Rejected" not in message:
            self.txt_manuscript.delete("1.0", "end")
            self._update_live_stats()
            self.lbl_contract_info.configure(text="No active contract selected.")
            self.build_job_board()
            self.build_library_view()

    # --- LIBRARY TAB ---
    def setup_library_tab(self):
        self.lbl_lib_title = ctk.CTkLabel(
            self.tab_library, 
            text="Completed Manuscript Archive", 
            font=("Arial", 18, "bold")
        )
        self.lbl_lib_title.pack(pady=10)

        self.scroll_library = ctk.CTkScrollableFrame(self.tab_library, width=880, height=470)
        self.scroll_library.pack(fill="both", expand=True, padx=20, pady=10)

        self.build_library_view()

    def build_library_view(self):
        for widget in self.scroll_library.winfo_children():
            widget.destroy()

        history = self.gc.db.get_submission_history() if hasattr(self.gc.db, "get_submission_history") else []
        if not history:
            ctk.CTkLabel(
                self.scroll_library, 
                text="No completed manuscripts yet. Accept contracts on the Job Board to get started!",
                font=("Arial", 13, "italic")
            ).pack(pady=20)
            return

        for entry in history:
            pub_name, topic, payout, mult, feedback, timestamp = entry

            card = ctk.CTkFrame(self.scroll_library)
            card.pack(fill="x", pady=6, padx=10)

            header = f"📖 {topic} | Publisher: {pub_name} ({timestamp})"
            details = f"Earned: {payout} Coins ({mult}x Multiplier)\nFeedback: {feedback}"

            ctk.CTkLabel(card, text=header, font=("Arial", 12, "bold"), anchor="w").pack(fill="x", padx=10, pady=(8, 2))
            ctk.CTkLabel(card, text=details, font=("Arial", 11), justify="left", anchor="w", wraplength=820).pack(fill="x", padx=10, pady=(0, 8))

    # --- COMMUNITY TAB ---
    def setup_community_tab(self):
        self.lbl_comm_title = ctk.CTkLabel(
            self.tab_community, 
            text="Community Investment Projects & Progression", 
            font=("Arial", 18, "bold")
        )
        self.lbl_comm_title.pack(pady=5)

        self.lbl_comm_status = ctk.CTkLabel(
            self.tab_community,
            text="",
            font=("Arial", 12),
            wraplength=850
        )
        self.lbl_comm_status.pack(pady=2)

        self.scroll_community = ctk.CTkScrollableFrame(self.tab_community, width=880, height=450)
        self.scroll_community.pack(fill="both", expand=True, padx=15, pady=10)

        self.build_community_view()

    def build_community_view(self):
        for widget in self.scroll_community.winfo_children():
            widget.destroy()

        if not hasattr(self.gc, "community_projects"):
            return

        tiers = {1: "Tier 1: Local Grassroots", 2: "Tier 2: Regional Industry", 3: "Tier 3: National Acclaim", 4: "Tier 4: Legendary Legacy"}

        for tier_num, tier_title in tiers.items():
            tier_projects = [p for p in self.gc.community_projects if p.get("tier") == tier_num]
            if not tier_projects:
                continue

            tier_hdr = ctk.CTkLabel(
                self.scroll_community, 
                text=f"--- {tier_title} ---", 
                font=("Arial", 14, "bold"), 
                text_color="#E5A93C"
            )
            tier_hdr.pack(anchor="w", pady=(15, 5), padx=10)

            for proj in tier_projects:
                invested = self.gc.db.get_project_investment(proj["id"]) if hasattr(self.gc.db, "get_project_investment") else 0
                goal = proj["goal"]
                progress = min(1.0, invested / goal)
                is_done = invested >= goal
                unlocked, lock_reason = self.gc.is_project_unlocked(proj["id"]) if hasattr(self.gc, "is_project_unlocked") else (True, "")

                card = ctk.CTkFrame(self.scroll_community)
                card.pack(fill="x", pady=6, padx=10)

                info_frame = ctk.CTkFrame(card, fg_color="transparent")
                info_frame.pack(side="left", fill="both", expand=True, padx=15, pady=10)

                if is_done:
                    status_text = f"✅ COMPLETED — Title: '{proj.get('title', 'N/A')}'"
                elif unlocked:
                    status_text = f"{invested} / {goal} Coins"
                else:
                    status_text = f"🔒 LOCKED"

                ctk.CTkLabel(info_frame, text=f"🏛️ {proj['name']} ({status_text})", font=("Arial", 13, "bold"), anchor="w").pack(fill="x")
                
                if unlocked:
                    ctk.CTkLabel(
                        info_frame, 
                        text=f"Effect: {proj.get('perk_desc', 'None')}", 
                        font=("Arial", 11, "bold"), 
                        text_color="#00D2FF", 
                        anchor="w"
                    ).pack(fill="x", pady=1)
                    ctk.CTkLabel(info_frame, text=proj.get("description", ""), font=("Arial", 11), justify="left", anchor="w", wraplength=500).pack(fill="x", pady=(2, 5))

                    progress_bar = ctk.CTkProgressBar(info_frame, width=480)
                    progress_bar.set(progress)
                    progress_bar.pack(anchor="w", pady=2)
                else:
                    ctk.CTkLabel(
                        info_frame, 
                        text=f"⚠️ {lock_reason}", 
                        font=("Arial", 11, "italic"), 
                        text_color="#FF9D00", 
                        anchor="w"
                    ).pack(fill="x", pady=4)

                btn_frame = ctk.CTkFrame(card, fg_color="transparent")
                btn_frame.pack(side="right", padx=15)

                if unlocked and not is_done:
                    ctk.CTkButton(btn_frame, text="+50", width=55, command=lambda p_id=proj["id"]: self.invest(p_id, 50)).pack(side="left", padx=3)
                    ctk.CTkButton(btn_frame, text="+250", width=65, command=lambda p_id=proj["id"]: self.invest(p_id, 250)).pack(side="left", padx=3)
                    ctk.CTkButton(btn_frame, text="+1k", width=55, command=lambda p_id=proj["id"]: self.invest(p_id, 1000)).pack(side="left", padx=3)
                elif is_done:
                    ctk.CTkLabel(btn_frame, text="Active Perk", font=("Arial", 12, "bold"), text_color="#4CAF50").pack(padx=10)

    def invest(self, project_id: str, amount: int):
        if hasattr(self.gc, "fund_project"):
            success, message = self.gc.fund_project(project_id, amount)
            self.lbl_comm_status.configure(text=message)
            self.update_header_display()
            self.build_community_view()
            self.build_job_board()

    # --- DEBUG MENU ---
    def open_debug_menu(self, event=None):
        if self.debug_window is None or not self.debug_window.winfo_exists():
            self.debug_window = ctk.CTkToplevel(self)
            self.debug_window.title("QuillForge Dev Tools")
            self.debug_window.geometry("300x250")
            self.debug_window.attributes("-topmost", True)

            ctk.CTkLabel(self.debug_window, text="⚙️ Developer Tools", font=("Arial", 16, "bold")).pack(pady=10)

            ctk.CTkButton(
                self.debug_window, 
                text="💰 +10,000 Coins", 
                command=self._debug_add_money
            ).pack(pady=5, fill="x", padx=20)

            ctk.CTkButton(
                self.debug_window, 
                text="📝 Auto-Fill Perfect Manuscript", 
                command=self._debug_autofill_editor
            ).pack(pady=5, fill="x", padx=20)

            ctk.CTkButton(
                self.debug_window, 
                text="🗑️ Reset Database", 
                fg_color="#D32F2F", 
                hover_color="#B71C1C",
                command=self._debug_wipe_save
            ).pack(pady=20, fill="x", padx=20)
        else:
            self.debug_window.focus()

    def _debug_add_money(self):
        if hasattr(self.gc, "debug_add_funds"):
            msg = self.gc.debug_add_funds(10000)
            self.update_header_display()
            self.lbl_result.configure(text=msg)

    def _debug_autofill_editor(self):
        if not self.gc.active_contract:
            self.lbl_result.configure(text="Accept a contract first!")
            return
            
        if hasattr(self.gc, "debug_generate_perfect_text"):
            text = self.gc.debug_generate_perfect_text()
            self.txt_manuscript.delete("1.0", "end")
            self.txt_manuscript.insert("1.0", text)
            self._update_live_stats()
            self.lbl_result.configure(text="Debug: Manuscript auto-filled with high-scoring keywords.")
            self.tabview.set("Manuscript Editor")

    def _debug_wipe_save(self):
        if hasattr(self.gc, "debug_reset_database"):
            msg = self.gc.debug_reset_database()
            self.update_header_display()
            self.build_job_board()
            self.build_library_view()
            self.build_community_view()
            self.lbl_result.configure(text=msg)