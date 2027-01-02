let elementsArray = document.querySelectorAll("input[type='password']");

elementsArray.forEach(function(elem) {
    elem.addEventListener("focus", function() {
        window.webkit.messageHandlers.eolie.postMessage("@EOLIE_FOCUS_MESSAGE@");
    });
});
