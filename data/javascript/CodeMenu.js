// A click on a 2FA code field asks Eolie to show saved codes.
// One listener on the document, so a field added later is included.
(function() {
    const types = ["text", "tel", "number", "password"];
    const named = /otp|2fa|mfa|two[-_]?factor|authenticator|one[-_]?time/i;

    function tokens(input) {
        return (input.getAttribute("autocomplete") || "")
            .trim().toLowerCase().split(/\s+/).filter(Boolean);
    }

    function banned(input) {
        return tokens(input).some(function(token) {
            return token.startsWith("cc-") || token.endsWith("-password");
        });
    }

    function shown(input) {
        return input.getClientRects().length > 0 && !input.disabled;
    }

    function rootOf(input) {
        return input.form || input.parentElement || document;
    }

    function oneDigit(input) {
        return input.tagName === "INPUT" && input.maxLength === 1 &&
            types.includes(input.type) && shown(input) && !banned(input);
    }

    function isCodeField(input) {
        if (!input || input.tagName !== "INPUT") {
            return false;
        }
        if (!types.includes(input.type) || !shown(input) || banned(input)) {
            return false;
        }
        if (tokens(input).includes("one-time-code")) {
            return true;
        }
        const label = (input.getAttribute("name") || "") + "\n" + (input.id || "");
        if (named.test(label)) {
            return true;
        }
        if (input.maxLength !== 1) {
            return false;
        }
        const group = Array.from(rootOf(input).querySelectorAll("input"))
            .filter(oneDigit);
        return group.length >= 6;
    }

    if (!window.eolie_code) {
        window.eolie_code = true;
        document.addEventListener("click", function(event) {
            const target = event.target;
            if (!target || !target.closest) {
                return;
            }
            const input = target.closest("input");
            if (!isCodeField(input)) {
                return;
            }
            window.eolie_code_field = input;
            alert("@EOLIE_CODE_MENU@");
        }, true);
    }
})();
