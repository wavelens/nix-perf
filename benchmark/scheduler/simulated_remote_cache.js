// SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io>
// SPDX-License-Identifier: MIT

import crypto from 'crypto';

function requestDelayMilliseconds(request) {
    const port = request.variables.server_port;
    const cacheAndPath = (port === '443' ? '' : port) + request.uri;
    const share = crypto.createHash('sha256').update(cacheAndPath).digest().readUInt32BE(0) / 2 ** 32;
    return share < 0.01 ? 1000 : 20 + 61 * share;
}

function delayThenServeFile(request) {
    setTimeout(() => request.internalRedirect('@package'), requestDelayMilliseconds(request));
}

export default { delayThenServeFile };
