# SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
# SPDX-License-Identifier: MIT

{
  # Fixed key for the virtual machines of the benchmark. Never use it anywhere else.
  environment.etc = {
    "package-signing-keys/secret".text =
      "benchmark-1:d8T55alu6YrhB6zDOpH5uFHBp43SWKe7Pkf6q4heIh0hcln1vgTUgtY/yqbDQTO0jYwiPiKBiU7xH7avSSx+Jw==";
    "package-signing-keys/public".text = "benchmark-1:IXJZ9b4E1ILWP8qmw0EztI2MIj4igYlO8R+2r0ksfic=";
  };
}
