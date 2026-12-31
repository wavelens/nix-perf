/* SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io> */
/* SPDX-License-Identifier: MIT */

{
  const openSelectedTopic = () => {
    const topic = document.getElementById(location.hash.slice(1));
    if (topic instanceof HTMLDetailsElement) topic.open = true;
  };
  addEventListener("hashchange", openSelectedTopic);
  openSelectedTopic();
}
