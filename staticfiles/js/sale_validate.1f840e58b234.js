// Validation d'une vente : un seul effet même si l'envoi est répété, et jamais « réussi »
// tant que le serveur n'a pas confirmé. Le serveur recalcule tout (prix, remises, plafonds).
(function () {
    "use strict";

    var form = document.getElementById("validate-form");
    if (!form) { return; }

    var API_URL = form.dataset.apiUrl;
    var RECEIPT_URL = form.dataset.receiptUrl;
    var errorEl = document.getElementById("validate-error");
    var button = document.getElementById("validate-button");
    var restartButton = document.getElementById("validate-new");
    var overrideBox = document.getElementById("override-box");
    var overrideInput = document.getElementById("override-reason");

    var idempotencyKey = AppApi.newKey();
    var sending = false;

    function el(tag, className, text) {
        var node = document.createElement(tag);
        if (className) { node.className = className; }
        if (text !== undefined) { node.textContent = text; }
        return node;
    }

    function showError(message, lines) {
        errorEl.textContent = "";
        errorEl.appendChild(el("strong", null, message));
        if (lines && lines.length) {
            var list = el("ul", "mb-0 mt-2");
            lines.forEach(function (t) { list.appendChild(el("li", null, t)); });
            errorEl.appendChild(list);
        }
        errorEl.hidden = false;
        errorEl.focus();
    }

    function clearError() { errorEl.hidden = true; errorEl.textContent = ""; }

    function setBusy(busy, label) {
        sending = busy;
        button.disabled = busy;
        button.textContent = busy ? "Validation…" : (label || "Valider la vente");
    }

    var xof = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 });
    function money(value) { return xof.format(value) + " XOF"; }

    function creditLines(d) {
        if (!d) { return []; }
        return [
            "Cette vente : " + money(d.sale_total),
            "Client : déjà dû " + money(d.customer_outstanding) + " sur un plafond de " + money(d.customer_limit),
            "Boutique : déjà dû " + money(d.shop_outstanding) + " sur un plafond de " + money(d.shop_limit)
        ];
    }

    function handle(result) {
        if (result.ok) {
            window.location.href = RECEIPT_URL;
            return;
        }
        // Résultat inconnu : même clé pour rejouer sans doublon.
        if (result.networkError || result.status >= 500) {
            setBusy(false, "Réessayer l'envoi");
            showError(
                "La réponse du serveur n'est pas arrivée. La vente est peut-être déjà validée.",
                ["Vérifiez d'abord la liste des ventes. Sinon cliquez sur « Réessayer l'envoi » : même si elle était déjà validée, le stock ne sortira qu'une seule fois."]
            );
            return;
        }
        var body = result.data || {};
        if (body.code === "IDEMPOTENCY_KEY_REUSED") {
            setBusy(false);
            showError("Cette demande ne correspond plus à l'envoi précédent.",
                ["Vérifiez d'abord la liste des ventes. Si la vente n'y est pas validée, cliquez sur « Recommencer la validation »."]);
            restartButton.hidden = false;
            return;
        }
        // Refus définitif : rien n'a été écrit, on peut corriger puis renvoyer avec une nouvelle clé.
        idempotencyKey = AppApi.newKey();
        setBusy(false);
        if (body.code === "CREDIT_LIMIT_EXCEEDED") {
            var lines = creditLines(body.details);
            if (body.details && body.details.can_override && overrideBox) {
                overrideBox.hidden = false;
                lines.push("Vous pouvez accorder une dérogation en indiquant un motif ci-dessous.");
                showError(body.message, lines);
                overrideInput.focus();
                return;
            }
            lines.push("Demandez au gérant d'autoriser une dérogation, ou réduisez la vente.");
            showError(body.message, lines);
            return;
        }
        showError(body.message || "La vente a été refusée.");
    }

    form.addEventListener("submit", function (event) {
        event.preventDefault();
        if (sending) { return; }
        clearError();
        var payload = {};
        if (overrideBox && !overrideBox.hidden) {
            payload.override_reason = overrideInput.value.trim();
            if (payload.override_reason.length < 5) {
                showError("Dérogation : précisez le motif (5 caractères au moins).");
                overrideInput.focus();
                return;
            }
        }
        setBusy(true);
        AppApi.postJson(API_URL, payload, idempotencyKey).then(handle);
    });

    restartButton.addEventListener("click", function () {
        idempotencyKey = AppApi.newKey();
        restartButton.hidden = true;
        clearError();
        setBusy(false);
    });
})();
