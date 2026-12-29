# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT


def destroy_builder_vm(builder: Any) -> None:
    builder.shutdown()
