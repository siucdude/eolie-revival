// Eolie replaces the words in @ signs with JSON strings
(function() {
    if (location.origin !== @ORIGIN@) {
        return;
    }
    const code = @CODE@;
    const field = window.eolie_code_field;
    if (!field || !field.isConnected) {
        return;
    }

    function fill(input, value) {
        // A number input drops a leading zero: 012345 would become 12345.
        if (input.type === "number") {
            input.type = "text";
        }
        input.value = value;
        // Pages that keep the value in a script only see these
        input.dispatchEvent(new Event("input", {bubbles: true}));
        input.dispatchEvent(new Event("change", {bubbles: true}));
    }

    const types = ["text", "tel", "number", "password"];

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

    const root = field.form || field.parentElement;
    const digits = root ? Array.from(root.querySelectorAll("input")).filter(function(input) {
        return input.maxLength === 1 && types.includes(input.type) &&
            shown(input) && !banned(input);
    }) : [];
    if (field.maxLength === 1 && digits.length >= 6 &&
            digits.indexOf(field) !== -1) {
        for (let i = 0; i < digits.length && i < code.length; i++) {
            fill(digits[i], code.charAt(i));
        }
        return;
    }
    fill(field, code);
})();
