/* SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io> */
/* SPDX-License-Identifier: MIT */

for (const button of document.querySelectorAll("button[data-copy]")) {
  button.addEventListener("click", async () => {
    await navigator.clipboard.writeText(button.dataset.copy);
    button.textContent = "Copied";
  });
}
