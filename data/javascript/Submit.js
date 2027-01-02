// Tells Eolie about a login, so that it can offer to save the password.
// Listens on the document: a form may be added long after the page loaded.
// Returns "1" while the page shows a password field, "0" otherwise.
(function() {
    const user_types = ["text", "email", "search", "tel"];

    function shown(input) {
        return input.getClientRects().length > 0 && !input.disabled;
    }

    function passwords(root) {
        return Array.from(root.querySelectorAll("input[type='password']")).filter(shown);
    }

    function key(input) {
        return input.getAttribute("name") || input.id || "";
    }

    // The filled password in root and the text field right before it. A form
    // can ask for a password only: the user name is then empty.
    function login(root) {
        const password = passwords(root).find(function(input) {
            return input.value != "";
        });
        if (password === undefined) {
            return null;
        }
        let user = null;
        for (const input of root.querySelectorAll("input")) {
            if (input === password) {
                break;
            }
            // input.type is "text" when the attribute is missing
            if (user_types.includes(input.type) && shown(input)) {
                user = input;
            }
        }
        return {user: user, password: password};
    }

    let reported = "";

    function report(root, action) {
        const found = login(root);
        if (found === null) {
            return;
        }
        const message = ["@EOLIE_SUBMIT@",
                         found.user === null ? "" : key(found.user),
                         found.user === null ? "" : found.user.value,
                         key(found.password),
                         found.password.value,
                         action || location.href].join("\n");
        if (message == reported) {
            return;
        }
        reported = message;
        window.webkit.messageHandlers.eolie.postMessage(message);
        // A login without a new page: its password field goes away
        let tries = 40;
        const timer = setInterval(function() {
            tries -= 1;
            // Not only "no password field": a button that shows the password
            // turns the field into a text one
            if (!(found.password.isConnected && shown(found.password)) &&
                    passwords(document).length == 0) {
                clearInterval(timer);
                reported = "";
                window.webkit.messageHandlers.eolie.postMessage("@EOLIE_LOGGED_IN@");
            } else if (tries == 0) {
                clearInterval(timer);
                reported = "";
            }
        }, 250);
    }

    if (!window.eolie_submit) {
        window.eolie_submit = true;
        document.addEventListener("submit", function(event) {
            // form.action is an input when the form has one named "action"
            const action = event.target.getAttribute("action") || "";
            report(event.target, new URL(action, location.href).href);
        }, true);
        // Pages that log in from a script, often with no form at all
        document.addEventListener("click", function(event) {
            const button = event.target.closest &&
                event.target.closest("button, input[type='submit'], input[type='button'], [role='button']");
            if (button) {
                report(button.closest("form") || document, "");
            }
        }, true);
        document.addEventListener("keydown", function(event) {
            if (event.key == "Enter" && event.target.type == "password") {
                report(event.target.closest("form") || document, "");
            }
        }, true);
    }
    return passwords(document).length > 0 ? "1" : "0";
})();
