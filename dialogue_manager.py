
import re
from context_manager import ContextManager
from slot_filler import SlotFiller
from response_generator import ResponseGenerator


class DialogueManager:
    def __init__(self, transaction_service, dispute_service, case_generator):
        self.context = ContextManager()
        self.slot_filler = SlotFiller()
        self.transaction_service = transaction_service
        self.dispute_service = dispute_service
        self.case_generator = case_generator

    def reset(self, session_id):
        self.context.clear(session_id)

    def handle_message(self, original_message, cleaned_message, entities, intent, session_id):
        ctx = self.context.get(session_id)
        message = cleaned_message.strip()
        lower = message.lower()

        # Handle an in-progress case action before generic cancel/yes/no intents.
        if ctx.get("pending") == "case_action_choice":
            if lower in ("cancel", "cancel case", "cancel dispute"):
                ctx.update(pending="case_action_confirm", case_action="Cancelled")
                return (
                    f"Please confirm: mark mock dispute case **{ctx['target_case_id']}** "
                    "as **Cancelled**? Reply **yes** to confirm or **no** to keep the case unchanged."
                )
            if lower in ("close", "close case", "close dispute"):
                ctx.update(pending="case_action_confirm", case_action="Closed")
                return (
                    f"Please confirm: mark mock dispute case **{ctx['target_case_id']}** "
                    "as **Closed**? Reply **yes** to confirm or **no** to keep the case unchanged."
                )
            return "Please choose **cancel** or **close**. No case status has been changed."

        if ctx.get("pending") == "case_action_confirm":
            if lower in ("yes", "confirm", "confirm cancellation", "confirm closure"):
                case_id = ctx.get("target_case_id")
                action = ctx.get("case_action")
                result = self.dispute_service.update_case_status(case_id, action)
                ctx.update(pending="complete", case_action=None, last_case=case_id)

                if not result:
                    return f"I couldn't find mock case **{case_id}**. No changes were made."

                if not result["changed"]:
                    return (
                        f"Case **{case_id}** is already **{result['status']}**. "
                        "No further changes were made."
                    )

                return (
                    f"Mock dispute case **{case_id}** has been marked **{result['status']}**. "
                    "The case record and its categories have been retained. This is a simulated action only."
                )

            if lower in ("no", "don't", "do not", "keep it", "keep case"):
                case_id = ctx.get("target_case_id")
                ctx.update(pending="complete", case_action=None)
                return f"No changes made. Mock dispute case **{case_id}** remains unchanged."

            return "Please reply **yes** to confirm the case status change or **no** to leave it unchanged."

        if intent == "case_action_request":
            case_id = self._resolve_case_id(message, ctx)

            if not case_id:
                return "Please provide the dispute case ID (for example, DSP000001) or its transaction ID."

            case = self.dispute_service.get_case(case_id)

            if not case:
                return f"I couldn't find mock case **{case_id}**. Please check the case ID."

            ctx.update(target_case_id=case["case_id"], last_case=case["case_id"])

            if case["status"] in ("Closed", "Cancelled"):
                return f"Mock case **{case_id}** is already **{case['status']}**. No changes were made."

            has_cancel = bool(re.search(r"\bcancel\b", lower))
            has_close = bool(re.search(r"\bclose\b", lower))

            if has_cancel and has_close:
                ctx.update(pending="case_action_choice", case_action=None)
                return (
                    f"You can cancel or close mock dispute case **{case_id}**. "
                    "Which action do you want: **cancel** or **close**? "
                    "I will ask for confirmation before changing its status."
                )

            action = "Cancelled" if has_cancel else "Closed"
            ctx.update(pending="case_action_confirm", case_action=action)

            return (
                f"Please confirm: mark mock dispute case **{case_id}** as **{action}**? "
                "Reply **yes** to confirm or **no** to keep the case unchanged."
            )

        if intent == "greeting":
            return (
                "Hello! I can help you raise a card transaction dispute. "
                "Please provide a transaction ID or merchant name."
            )

        if intent == "help":
            return (
                "I can find a synthetic card transaction, collect a dispute reason, "
                "add another category to an existing case, close or cancel a mock dispute "
                "case after confirmation, and retrieve mock case details or status. "
                "Start by sharing a transaction ID such as TXN1001."
            )

        if intent == "cancel":
            self.reset(session_id)
            return (
                "No problem. I have cleared the current dispute conversation. "
                "Any already-created mock cases remain saved."
            )

        # Handle questions about closing/cancelling an existing case.
        if intent == "case_cancel_question":
            case_id = self._resolve_case_id(message, ctx)

            if not case_id:
                return (
                    "Please provide the dispute case ID (for example, DSP000001) "
                    "or its transaction ID so I can find the case you want to close or cancel."
                )

            case = self.dispute_service.get_case(case_id)

            if not case:
                return f"I couldn't find mock case **{case_id}**. Please check the case ID."

            ctx.update(target_case_id=case["case_id"], last_case=case["case_id"])

            if case["status"] in ("Closed", "Cancelled"):
                return f"Mock case **{case_id}** is already **{case['status']}**. No changes were made."

            has_cancel = bool(re.search(r"\bcancel\b", lower))
            has_close = bool(re.search(r"\bclose\b", lower))

            if has_cancel and has_close:
                ctx.update(pending="case_action_choice", case_action=None)
                return (
                    f"You can cancel or close mock dispute case **{case_id}**. "
                    "Which action do you want: **cancel** or **close**? "
                    "I will ask for confirmation before changing its status."
                )

            action = "Cancelled" if has_cancel else "Closed"
            ctx.update(pending="case_action_confirm", case_action=action)

            return (
                f"Please confirm: mark mock dispute case **{case_id}** as **{action}**? "
                "Reply **yes** to confirm or **no** to keep the case unchanged."
            )

        # Handle case status and details requests.
        if intent in ("status", "case_details"):
            match = re.search(r"\bDSP\d{6}\b", message.upper())
            case_id = match.group(0) if match else (
                ctx.get("last_case") or ctx.get("target_case_id")
            )

            if not case_id:
                return "Please provide your dispute case ID (for example, DSP000001)."

            case = self.dispute_service.get_case(case_id)

            if not case:
                return f"I couldn't find mock case **{case_id}**. Please check the case ID."

            selected_transaction = self.transaction_service.find_by_id(case["transaction_id"])

            ctx.update(
                target_case_id=case["case_id"],
                last_case=case["case_id"],
                transaction=selected_transaction
            )

            if intent == "case_details":
                categories = case.get("categories") or []

                category_lines = "\n".join(
                    f"- {self.slot_filler.display_reason(item['category'])}"
                    for item in categories
                ) or f"- {self.slot_filler.display_reason(case['reason'])}"

                return (
                    f"**Details for mock dispute case {case_id}:**\n\n"
                    f"- **Case ID:** {case['case_id']}\n"
                    f"- **Transaction:** {case['transaction_id']}\n"
                    f"- **Dispute categories:**\n{category_lines}\n"
                    f"- **Status:** {case['status']}\n"
                    f"- **Created at:** {case['created_at']}\n\n"
                    "This is a simulated case for assignment demonstration only."
                )

            return (
                f"Mock case **{case_id}** is registered with status: **{case['status']}**."
            )

        # Extract transaction ID before merchant-name or dispute-reason processing.
        transaction_id = entities.get("transaction_id")

        if not transaction_id:
            txn_match = re.search(r"\bTXN\d{4,}\b", message.upper())
            transaction_id = txn_match.group(0) if txn_match else None

        # Handle transaction-ID switching in an active transaction workflow.
        if transaction_id and ctx.get("pending") in (
            "add_category", "transaction", "reason", "review", "complete"
        ):
            transaction = self.transaction_service.find_by_id(transaction_id)

            if not transaction:
                return (
                    f"I couldn't find transaction **{transaction_id}** in the synthetic records. "
                    "Your existing dispute case has not been changed. "
                    "Please check the ID or provide another transaction ID."
                )

            if transaction.get("disputed"):
                existing = self.dispute_service.get_case_by_transaction(transaction_id)

                if existing:
                    ctx.update(
                        transaction=transaction,
                        target_case_id=existing["case_id"],
                        last_case=existing["case_id"],
                        pending=None,
                        reason=None,
                        details=None
                    )

                    if self._case_is_inactive(existing):
                        return self._inactive_case_message(existing, transaction_id)

                    return (
                        f"Transaction **{transaction_id}** already has mock dispute case "
                        f"**{existing['case_id']}** with status **{existing['status']}**. "
                        "Would you like to add another category to this case or view its details?"
                    )

                return (
                    f"Transaction **{transaction_id}** is already marked as disputed. "
                    "Your previous case remains unchanged. Please contact the demo administrator."
                )

            previous_case = ctx.get("target_case_id") or ctx.get("last_case")
            previous_transaction = ctx.get("transaction")
            previous_transaction_id = (
                previous_transaction.get("transaction_id")
                if previous_transaction else None
            )
            new_transaction_id = transaction.get("transaction_id")

            ctx.update(
                transaction=transaction,
                pending="reason",
                reason=None,
                details=None,
                target_case_id=None,
                last_case=previous_case
            )

            if previous_case:
                intro = (
                    f"You selected a different transaction. Your existing case "
                    f"**{previous_case}** remains unchanged.\n\n"
                )
            elif previous_transaction_id and previous_transaction_id != new_transaction_id:
                intro = (
                    "You switched to a different transaction. "
                    "Let's start a new dispute.\n\n"
                )
            elif previous_transaction_id == new_transaction_id:
                intro = "You're continuing with the same transaction.\n\n"
            else:
                intro = "I found your transaction. Let's start a new dispute.\n\n"

            return (
                intro
                + self._transaction_summary(transaction)
                + "\n\n"
                + ResponseGenerator.ask_reason()
            )

        # IMPORTANT: Handle merchant switching before add-category and reason processing.
        # This supports merchant-to-merchant switching in all active workflows.
        if not transaction_id and ctx.get("pending") in (
            "transaction", "reason", "review", "complete", "add_category"
        ):
            merchant_transaction = self.transaction_service.find_by_merchant(message)

            if merchant_transaction:
                merchant_transaction_id = merchant_transaction.get("transaction_id")

                if merchant_transaction.get("disputed"):
                    existing = self.dispute_service.get_case_by_transaction(
                        merchant_transaction_id
                    )

                    if existing:
                        ctx.update(
                            transaction=merchant_transaction,
                            target_case_id=existing["case_id"],
                            last_case=existing["case_id"],
                            pending=None,
                            reason=None,
                            details=None
                        )

                        if self._case_is_inactive(existing):
                            return self._inactive_case_message(
                                existing, merchant_transaction_id
                            )

                        return (
                            f"That transaction already has mock dispute case "
                            f"**{existing['case_id']}** with status **{existing['status']}**. "
                            "Would you like to view its details or add another category?"
                        )

                    return (
                        f"Transaction **{merchant_transaction_id}** is already marked as disputed. "
                        "Your currently selected transaction and any existing case remain unchanged. "
                        "Please choose another transaction."
                    )

                previous_case = ctx.get("target_case_id") or ctx.get("last_case")
                previous_transaction = ctx.get("transaction")
                previous_transaction_id = (
                    previous_transaction.get("transaction_id")
                    if previous_transaction else None
                )

                ctx.update(
                    transaction=merchant_transaction,
                    pending="reason",
                    reason=None,
                    details=None,
                    target_case_id=None,
                    last_case=previous_case
                )

                if previous_case:
                    intro = (
                        f"You selected a different transaction. Your existing case "
                        f"**{previous_case}** remains unchanged.\n\n"
                    )
                elif previous_transaction_id and previous_transaction_id != merchant_transaction_id:
                    intro = (
                        "You switched to a different transaction. "
                        "Let's start a new dispute.\n\n"
                    )
                elif previous_transaction_id == merchant_transaction_id:
                    intro = "You're continuing with the same transaction.\n\n"
                else:
                    intro = "I found your transaction. Let's start a new dispute.\n\n"

                return (
                    intro
                    + self._transaction_summary(merchant_transaction)
                    + "\n\n"
                    + ResponseGenerator.ask_reason()
                )

        # Handle an explicit request to add a category to an existing case.
        if intent == "add_category":
            case_id = self._resolve_case_id(message, ctx)

            if not case_id:
                return "Please provide the transaction ID or case ID so I can find the existing dispute."

            case = self.dispute_service.get_case(case_id)

            if not case:
                return (
                    f"I couldn't find an existing mock case for **{case_id}**. "
                    "Please check the transaction or case ID."
                )

            ctx.update(target_case_id=case["case_id"], last_case=case["case_id"])

            if self._case_is_inactive(case):
                return self._inactive_case_message(case)

            ctx.update(pending="add_category")
            return self._category_prompt(case)

        # Handle help while adding a category.
        if ctx.get("pending") == "add_category" and intent == "dispute_category_help":
            case_id = ctx.get("target_case_id") or ctx.get("last_case")
            case = self.dispute_service.get_case(case_id) if case_id else None

            if case:
                if self._case_is_inactive(case):
                    return self._inactive_case_message(case)
                return self._category_prompt(case)

            return (
                "Available categories are: Unauthorized transaction, Duplicate charge, "
                "Wrong amount, Goods/services not received, and Refund not received. "
                "Please choose a category to add."
            )

        # Process the selected additional category.
        if ctx.get("pending") == "add_category":
            category = self.slot_filler.extract_reason(message)

            if not category:
                return (
                    "I couldn't identify that category. Please choose: unauthorized, "
                    "duplicate charge, wrong amount, goods/services not received, "
                    "or refund not received."
                )

            case_id = ctx.get("target_case_id")
            case = self.dispute_service.get_case(case_id) if case_id else None

            if not case:
                ctx.update(pending=None)
                return (
                    "I couldn't find the existing mock case. No category was added. "
                    "Please provide the case ID to continue."
                )

            if self._case_is_inactive(case):
                ctx.update(pending="complete")
                return self._inactive_case_message(case)

            result = self.dispute_service.add_category(
                case_id,
                category,
                self.slot_filler.extract_details(message)
            )

            if result["duplicate"]:
                ctx.update(
                    pending="add_category",
                    target_case_id=case_id,
                    last_case=case_id
                )
                return (
                    f"**{self.slot_filler.display_reason(category)}** is already included "
                    f"in case **{case_id}**. No duplicate category was added. "
                    "Please choose a different category to add."
                )

            ctx.update(pending=None, last_case=case_id)
            case = self.dispute_service.get_case(case_id)

            labels = "\n".join(
                f"- {self.slot_filler.display_reason(item['category'])}"
                for item in (case.get("categories") or [])
            )

            return (
                f"**{self.slot_filler.display_reason(category)}** has been added to "
                f"existing mock dispute case **{case_id}**.\n\n"
                f"Your case now contains:\n{labels}\n\n"
                f"**Status:** {case['status']}\n"
                "The existing case ID and status have been retained. No new case was created."
            )

        if intent == "new_transaction_question":
            ctx.update(pending="transaction")
            return (
                "Yes. You can raise a dispute for another transaction. "
                "Please provide the new transaction ID (for example, TXN1002) or its merchant name. "
                "I'll look it up and start a separate dispute case if it does not already have one. "
                "Your existing submitted case will remain unchanged."
            )

        if intent == "selected_transaction_question":
            transaction = ctx.get("transaction")

            if transaction:
                return (
                    f"The currently selected transaction is **{transaction['transaction_id']}** "
                    f"({transaction['merchant']}, ₹{transaction['amount']:.2f}). "
                    "You can provide a different transaction ID to start a separate dispute."
                )

            case_id = ctx.get("target_case_id") or ctx.get("last_case")

            if case_id:
                case = self.dispute_service.get_case(case_id)

                if case:
                    transaction = self.transaction_service.find_by_id(case["transaction_id"])

                    if transaction:
                        ctx.update(transaction=transaction)
                        return (
                            f"The transaction associated with your most recently viewed case "
                            f"**{case_id}** is **{transaction['transaction_id']}** "
                            f"({transaction['merchant']}). "
                            "You can provide another transaction ID to start a separate dispute."
                        )

            return (
                "No transaction is currently selected. "
                "Please provide a transaction ID (for example, TXN1001) to begin."
            )

        if intent == "duplicate_case_question":
            transaction = ctx.get("transaction")
            txn_id = transaction.get("transaction_id") if transaction else None

            if not txn_id:
                txn_match = re.search(r"\bTXN\d{4,}\b", message.upper())
                txn_id = txn_match.group(0) if txn_match else None

            if txn_id:
                existing = self.dispute_service.get_case_by_transaction(txn_id)

                if existing:
                    ctx.update(
                        target_case_id=existing["case_id"],
                        last_case=existing["case_id"]
                    )

                    if self._case_is_inactive(existing):
                        return self._inactive_case_message(existing, txn_id)

                    return (
                        f"Transaction **{txn_id}** already has mock dispute case "
                        f"**{existing['case_id']}** with status **{existing['status']}**. "
                        "Would you like to add another category to the existing case, "
                        "or view its details?"
                    )

                return (
                    f"Transaction **{txn_id}** does not yet have a registered dispute case. "
                    "You can start a new dispute."
                )

            return "Please provide the transaction ID first so I can check whether a dispute exists."

        if intent == "dispute_category_help":
            return (
                "You can choose one of these dispute categories:\n\n"
                "- **Unauthorized transaction:** You did not make or recognize the payment.\n"
                "- **Duplicate charge:** The same payment was charged more than once.\n"
                "- **Wrong amount:** The charged amount is incorrect.\n"
                "- **Goods/services not received:** You paid but did not receive the item or service.\n"
                "- **Refund not received:** A merchant refund has not appeared in your account.\n\n"
                "Please describe the category that best matches your issue."
            )

        if intent == "transaction_id_help":
            transaction = ctx.get("transaction")

            if transaction:
                return (
                    "A transaction ID is the unique reference for a card payment. "
                    f"For the currently selected transaction, it is **{transaction['transaction_id']}**. "
                    "You can usually find it in your banking app's transaction details or statement."
                )

            return (
                "A transaction ID is a unique reference assigned to a card payment. "
                "In this demo, it looks like **TXN1001**. You can find sample IDs in the sidebar, "
                "or share a merchant name and I can search the synthetic transaction list."
            )

        # Confirm and create a mock dispute case.
        if lower in ("confirm", "yes", "submit", "submit dispute", "confirm dispute") and ctx.get("pending") == "review":
            try:
                case = self.case_generator.create_case(
                    ctx["transaction"],
                    ctx["reason"],
                    ctx.get("details")
                )

            except ValueError:
                txn_id = ctx.get("transaction", {}).get("transaction_id")
                existing = (
                    self.dispute_service.get_case_by_transaction(txn_id)
                    if txn_id else None
                )

                if existing:
                    ctx.update(
                        target_case_id=existing["case_id"],
                        last_case=existing["case_id"],
                        pending=None
                    )
                    return (
                        f"Transaction **{txn_id}** already has mock dispute case "
                        f"**{existing['case_id']}**. I have not created another case. "
                        "Would you like to add another category to the existing case or view its details?"
                    )

                return (
                    "I couldn't submit this mock dispute because the transaction already appears to have "
                    "a dispute or its status has changed. Please check the transaction and try again."
                )

            ctx.update(
                last_case=case["case_id"],
                target_case_id=case["case_id"],
                pending="complete"
            )

            return (
                "Your mock dispute case has been created successfully.\n\n"
                f"- **Case ID:** {case['case_id']}\n"
                f"- **Transaction:** {case['transaction_id']}\n"
                f"- **Category:** {self.slot_filler.display_reason(case['reason'])}\n"
                f"- **Status:** {case['status']}\n\n"
                "This is a simulated case for assignment demonstration only; "
                "no real bank dispute has been submitted."
            )

        if lower in ("no", "edit", "change") and ctx.get("pending") == "review":
            ctx.update(pending="reason")
            return (
                "What would you like to change? You can provide a different dispute reason "
                "or a different transaction ID."
            )

        # Handle an initial transaction ID when no active workflow has handled it.
        if transaction_id:
            transaction = self.transaction_service.find_by_id(transaction_id)

            if not transaction:
                return (
                    f"I couldn't find transaction **{transaction_id}** in the synthetic records. "
                    "Please check the ID or provide a merchant name."
                )

            if transaction.get("disputed"):
                existing = self.dispute_service.get_case_by_transaction(transaction_id)

                if existing:
                    ctx.update(
                        transaction=transaction,
                        target_case_id=existing["case_id"],
                        last_case=existing["case_id"]
                    )

                    if self._case_is_inactive(existing):
                        return self._inactive_case_message(existing, transaction_id)

                    return (
                        f"Transaction **{transaction_id}** already has mock dispute case "
                        f"**{existing['case_id']}** with status **{existing['status']}**. "
                        "Would you like to **add another category** to the existing case "
                        "or **view its details**?"
                    )

                return (
                    f"Transaction **{transaction_id}** is already marked as disputed. "
                    "Please contact the demo administrator."
                )

            ctx.update(
                transaction=transaction,
                pending="reason",
                reason=None,
                details=None,
                target_case_id=None,
            )

            return (
                self._transaction_summary(transaction)
                + "\n\n"
                + ResponseGenerator.ask_reason()
            )

        # Handle an initial merchant name when no transaction is currently selected.
        if not ctx.get("transaction"):
            transaction = self.transaction_service.find_by_merchant(message)

            if transaction:
                if transaction.get("disputed"):
                    existing = self.dispute_service.get_case_by_transaction(
                        transaction["transaction_id"]
                    )

                    if existing:
                        ctx.update(
                            transaction=transaction,
                            target_case_id=existing["case_id"],
                            last_case=existing["case_id"]
                        )

                        if self._case_is_inactive(existing):
                            return self._inactive_case_message(
                                existing, transaction["transaction_id"]
                            )

                        return (
                            f"That transaction already has mock dispute case "
                            f"**{existing['case_id']}** with status **{existing['status']}**. "
                            "Would you like to add another category to the existing case "
                            "or view its details?"
                        )

                ctx.update(transaction=transaction, pending="reason")

                return (
                    self._transaction_summary(transaction)
                    + "\n\n"
                    + ResponseGenerator.ask_reason()
                )

            if intent in ("dispute", "unauthorized") or ctx.get("pending") == "transaction":
                return ResponseGenerator.ask_transaction()

            return (
                "I can help with a card dispute. Please provide a transaction ID "
                "(for example, TXN1001) or merchant name."
            )

        # Handle additional categories after a dispute has been submitted.
        if ctx.get("pending") == "complete":
            category = self.slot_filler.extract_reason(message)
            case_id = ctx.get("target_case_id") or ctx.get("last_case")

            if category and case_id:
                case = self.dispute_service.get_case(case_id)

                if case:
                    if self._case_is_inactive(case):
                        return self._inactive_case_message(case)

                    result = self.dispute_service.add_category(
                        case_id,
                        category,
                        self.slot_filler.extract_details(message)
                    )

                    if result["duplicate"]:
                        ctx.update(
                            pending="add_category",
                            target_case_id=case_id,
                            last_case=case_id
                        )
                        return (
                            f"**{self.slot_filler.display_reason(category)}** is already included "
                            f"in case **{case_id}**. No duplicate category was added. "
                            "Please choose a different category, or ask to view the case details."
                        )

                    ctx.update(
                        pending="complete",
                        target_case_id=case_id,
                        last_case=case_id
                    )

                    updated_case = self.dispute_service.get_case(case_id)

                    labels = "\n".join(
                        f"- {self.slot_filler.display_reason(item['category'])}"
                        for item in (updated_case.get("categories") or [])
                    )

                    return (
                        f"**{self.slot_filler.display_reason(category)}** has been added "
                        f"to existing mock dispute case **{case_id}**.\n\n"
                        f"Your case now contains:\n{labels}\n\n"
                        f"**Status:** {updated_case['status']}\n"
                        "The existing case ID and status have been retained. No new case was created. "
                        "You can add another category or ask for case details."
                    )

            return (
                "Your previous mock dispute has already been submitted. "
                "You can ask for its details or status, add another category, "
                "or start a new dispute using a different transaction ID or merchant name."
            )

        # Extract the dispute reason and show the review screen.
        reason = self.slot_filler.extract_reason(message)

        if not reason:
            if ctx.get("pending") == "reason":
                return (
                    "I couldn't identify the dispute reason. Please choose or describe one: "
                    "unauthorized, duplicate charge, wrong amount, goods/services not received, "
                    "or refund not received."
                )

            return "Your transaction is selected. Please tell me why you want to dispute it."

        ctx.update(
            reason=reason,
            details=self.slot_filler.extract_details(message),
            pending="review"
        )

        transaction = ctx["transaction"]

        return (
            "**Please review your dispute details:**\n\n"
            f"- Transaction: {transaction['transaction_id']}\n"
            f"- Merchant: {transaction['merchant']}\n"
            f"- Transaction amount: ₹{transaction['amount']:.2f}\n"
            f"- Dispute category: {self.slot_filler.display_reason(reason)}\n\n"
            "Reply **confirm** to generate the mock dispute case, or provide a different "
            "reason/transaction ID to correct the details."
        )

    @staticmethod
    def _case_is_inactive(case):
        return case.get("status") in ("Closed", "Cancelled")

    @staticmethod
    def _inactive_case_message(case, transaction_id=None):
        transaction_text = (
            f" for transaction **{transaction_id}**"
            if transaction_id else ""
        )
        return (
            f"Mock dispute case **{case['case_id']}**{transaction_text} is already "
            f"**{case['status']}**. The case record and its categories are retained. "
            "No new category can be added to a closed or cancelled case. "
            "You can ask to view the case details or status."
        )

    def _resolve_case_id(self, message, ctx):
        case_match = re.search(r"\bDSP\d{6}\b", message.upper())

        if case_match:
            return case_match.group(0)

        txn_match = re.search(r"\bTXN\d{4,}\b", message.upper())

        if txn_match:
            case = self.dispute_service.get_case_by_transaction(txn_match.group(0))
            return case["case_id"] if case else None

        return ctx.get("target_case_id") or ctx.get("last_case")

    def _category_prompt(self, case):
        current = [
            self.slot_filler.display_reason(item["category"])
            for item in (case.get("categories") or [])
        ]

        current_text = (
            ", ".join(current)
            if current
            else self.slot_filler.display_reason(case["reason"])
        )

        existing_codes = {
            item["category"] for item in (case.get("categories") or [])
        } or {case.get("reason")}

        remaining = [
            (code, label)
            for code, label in self.slot_filler.available_categories()
            if code not in existing_codes
        ]

        remaining_text = "\n".join(
            f"- {label}" for _, label in remaining
        )

        if not remaining_text:
            remaining_text = (
                "No additional categories remain; all available categories are already included."
            )

        return (
            f"Your existing case is **{case['case_id']}** "
            f"for transaction **{case['transaction_id']}**.\n"
            f"Current categories: **{current_text}**.\n\n"
            "Choose one of the following additional categories "
            "(already-added categories are excluded):\n"
            f"{remaining_text}"
        )

    def _transaction_summary(self, transaction):
        return (
            "I found this transaction:\n"
            f"- Transaction ID: **{transaction['transaction_id']}**\n"
            f"- Merchant: **{transaction['merchant']}**\n"
            f"- Date: {transaction['transaction_date']}\n"
            f"- Amount: **₹{transaction['amount']:.2f}**\n"
            f"- Status: {transaction['status']}"
        )
