/* SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io> */
/* SPDX-License-Identifier: MIT */

{
  const input = document.getElementById("published-only");
  const isCookieOff = () => document.cookie.split("; ").includes("published_only=no");
  input.checked = !isCookieOff() && new URLSearchParams(location.search).get("published_only") !== "no";
  input.addEventListener("change", () => {
    document.cookie = `published_only=${input.checked ? "yes" : "no"}; path=/; max-age=31536000; samesite=lax`;
  });
  addEventListener("pageshow", (event) => {
    if (event.persisted && input.checked === isCookieOff()) input.click();
  });
}
