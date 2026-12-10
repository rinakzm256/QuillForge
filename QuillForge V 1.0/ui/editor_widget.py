import os
import customtkinter as ctk
from tkinter import filedialog, messagebox

class TextEditorWidget(ctk.CTkFrame):
    def __init__(self, master, game_controller, update_ui_callback, **kwargs):
        super().__init__(master, **kwargs)
        self.game_controller = game_controller
        self.update_ui_callback = update_ui_callback
        
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.header_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.header_frame.grid(row=0, column=0, padx=10, pady=10, sticky="ew")
        
        self.title_label = ctk.CTkLabel(self.header_frame, text="Current Manuscript", font=("Arial", 16, "bold"))
        self.title_label.pack(side="left")

        self.submit_button = ctk.CTkButton(self.header_frame, text="Submit to Client", fg_color="green", command=self.submit_manuscript)
        self.submit_button.pack(side="right", padx=5)

        self.save_button = ctk.CTkButton(self.header_frame, text="Save to Disk", command=self.save_file)
        self.save_button.pack(side="right", padx=5)

        self.textbox = ctk.CTkTextbox(self, wrap="word", font=("Arial", 14))
        self.textbox.grid(row=1, column=0, padx=10, pady=(0, 10), sticky="nsew")

    def save_file(self):
        file_path = filedialog.asksaveasfilename(defaultextension=".txt", title="Save Manuscript")
        if file_path:
            with open(file_path, "w", encoding="utf-8") as file:
                file.write(self.textbox.get("0.0", "end-1c"))
            messagebox.showinfo("Success", f"Saved to {os.path.basename(file_path)}")

    def submit_manuscript(self):
        content = self.textbox.get("0.0", "end-1c")
        if len(content.strip()) < 10:
            messagebox.showwarning("Warning", "Manuscript is too short to submit.")
            return
            
        success, message = self.game_controller.process_submission(content)
        if success:
            messagebox.showinfo("Contract Complete", message)
            self.textbox.delete("0.0", "end")
            self.update_ui_callback()
        else:
            messagebox.showerror("Error", message)