// Affiche un message clair quand la connexion est coupée : aucune opération
// ne doit être présentée comme réussie tant que le serveur ne l'a pas confirmée.
(function () {
    "use strict";
    var notice = document.getElementById("offline-notice");
    if (!notice) { return; }

    function refresh() {
        notice.hidden = navigator.onLine;
    }

    window.addEventListener("online", refresh);
    window.addEventListener("offline", refresh);
    refresh();
})();
