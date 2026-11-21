// Envoi JSON vers l'API : jeton CSRF, clé d'idempotence et résultat toujours explicite.
// Règle du dossier : une opération non confirmée par le serveur n'est jamais présentée comme réussie.
(function (global) {
    "use strict";

    function readCookie(name) {
        var parts = document.cookie ? document.cookie.split("; ") : [];
        for (var i = 0; i < parts.length; i++) {
            var pair = parts[i].split("=");
            if (pair[0] === name) { return decodeURIComponent(pair.slice(1).join("=")); }
        }
        return "";
    }

    function csrfToken() {
        var input = document.querySelector("input[name=csrfmiddlewaretoken]");
        return (input && input.value) || readCookie("csrftoken") || "";
    }

    // Une clé désigne UNE opération logique : on la garde pour rejouer, on la change pour une nouvelle saisie.
    function newKey() {
        var c = global.crypto;
        if (c && typeof c.randomUUID === "function") { return c.randomUUID(); }
        var bytes = new Uint8Array(16);
        if (c && c.getRandomValues) {
            c.getRandomValues(bytes);
        } else {
            for (var i = 0; i < bytes.length; i++) { bytes[i] = Math.floor(Math.random() * 256); }
        }
        return Array.prototype.map.call(bytes, function (b) {
            return ("0" + b.toString(16)).slice(-2);
        }).join("");
    }

    // Retourne toujours { ok, status, data, networkError } et ne lève jamais d'exception.
    function postJson(url, body, idempotencyKey) {
        var headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-CSRFToken": csrfToken()
        };
        if (idempotencyKey) { headers["Idempotency-Key"] = idempotencyKey; }

        return fetch(url, {
            method: "POST",
            credentials: "same-origin",
            headers: headers,
            body: JSON.stringify(body)
        }).then(function (response) {
            return response.json().catch(function () { return null; }).then(function (data) {
                return { ok: response.ok, status: response.status, data: data, networkError: false };
            });
        }).catch(function () {
            return { ok: false, status: 0, data: null, networkError: true };
        });
    }

    global.AppApi = { postJson: postJson, newKey: newKey };
})(window);
