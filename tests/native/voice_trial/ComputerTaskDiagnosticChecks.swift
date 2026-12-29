// Copyright 2026 Computer Use Agent contributors
import Foundation

private func check(_ condition: @autoclosure () -> Bool, _ id: String) {
    if !condition() { print("FAIL " + id); exit(1) }
}
private func fields(_ line: String) -> [String: String] {
    let parts = line.split(separator: " ").map { $0.split(separator: "=", maxSplits: 1) }
    check(parts.allSatisfy { $0.count == 2 }, "fixed_key_value_shape")
    let keys = parts.map { String($0[0]) }
    check(Set(keys).count == keys.count, "no_duplicate_fields")
    return Dictionary(uniqueKeysWithValues: parts.map { (String($0[0]), String($0[1])) })
}
private func result(status: ComputerTaskStatus = .unsupported,
                    reason: ComputerTaskReason = .unsupported,
                    effect: ComputerTaskEffect = .none,
                    plans: Int = 0, actions: Int = 0,
                    observations: Int = 1, elapsed: Int = 0) -> ComputerTaskResult {
    ComputerTaskResult(taskID: "CANARY_TASK_ID", status: status, effect: effect,
        actionCount: actions, planCount: plans, observationCount: observations,
        elapsedMs: elapsed, reason: reason, clarificationQuestion: "CANARY_QUESTION_REQUEST_UI_URL")
}
@main struct ComputerTaskDiagnosticChecks {
    static func main() {
        let terminalKeys = Set(["event", "phase", "status", "reason", "effect", "plans", "actions", "observations", "elapsed_ms"])
        func terminal(_ value: ComputerTaskResult) -> [String: String] {
            let line = TrialLog.computerTaskLine(value)
            check(!line.contains("CANARY"), "terminal_privacy")
            let parsed = fields(line)
            check(Set(parsed.keys).isSubset(of: terminalKeys), "terminal_closed_fields")
            check(parsed["event"] == "computer_task_finished", "terminal_fixed_event")
            check(parsed["status"] == value.status.rawValue && parsed["reason"] == value.reason.rawValue && parsed["effect"] == value.effect.rawValue, "closed_result_values")
            return parsed
        }
        check(TrialLog.computerTaskLine(result()) == "event=computer_task_finished phase=initial_observation status=unsupported reason=unsupported effect=none plans=0 actions=0 observations=1 elapsed_ms=0", "terminal_exact_initial")
        check(terminal(result(plans: 1))["phase"] == "completion_verification", "terminal_completion")
        check(terminal(result(plans: 11))["phase"] == "completion_verification", "terminal_completion_max")
        for value in [Int.min, -1, 0, 1, 11, 12, Int.max] {
            let parsed = terminal(result(plans: value))
            let expected = value == 0 ? "initial_observation" : (1...11).contains(value) ? "completion_verification" : "invalid_counter"
            check(parsed["phase"] == expected, "terminal_phase_boundaries")
            check(parsed["plans"] == ((0...11).contains(value) ? String(value) : nil), "terminal_plans_bounds")
        }
        for (name, maximum) in [("actions", 10), ("observations", 11), ("elapsed_ms", 60000)] {
            for value in [Int.min, -1, 0, maximum, maximum + 1, Int.max] {
                let valueResult = result(actions: name == "actions" ? value : 0,
                    observations: name == "observations" ? value : 1,
                    elapsed: name == "elapsed_ms" ? value : 0)
                let parsed = terminal(valueResult)
                check(parsed[name] == ((0...maximum).contains(value) ? String(value) : nil), "terminal_counter_bounds")
            }
        }
        let statuses: [ComputerTaskStatus] = [.succeeded, .clarification, .cancelled, .limit, .denied,
            .unsupported, .staleContext, .failed, .unknown, .busy]
        let reasons: [ComputerTaskReason] = [.complete, .busy, .denied, .unsupported, .staleContext,
            .invalidInput, .invalidPlan, .invalidClock, .deadline, .actionLimit,
            .confirmationDenied, .providerFailure, .cleanupUnknown, .cancelled,
            .postconditionFalse, .executorRejected]
        for status in statuses {
            for reason in reasons {
                for effect: ComputerTaskEffect in [.none, .verified, .unknown] {
                    let parsed = terminal(result(status: status, reason: reason, effect: effect, plans: -1))
                    check(parsed["phase"] == (status == .unsupported ? "invalid_counter" : "terminal"), "other_status_terminal")
                }
            }
        }
        let readKeys = Set(["event", "operation", "stage", "reason", "ax_code", "attribute", "nodes", "depth", "count"])
        func read(_ diagnostic: SystemUIReadDiagnostic) -> [String: String] {
            let parsed = fields(diagnostic.line)
            check(Set(parsed.keys).isSubset(of: readKeys), "read_closed_fields")
            check(parsed["event"] == "system_ui_read_failed", "read_fixed_event")
            check(parsed["operation"] == diagnostic.operation.rawValue && parsed["stage"] == diagnostic.stage.rawValue && parsed["reason"] == diagnostic.reason.rawValue, "read_closed_values")
            return parsed
        }
        let minimal = SystemUIReadDiagnostic(operation: .observe, stage: .context, reason: .unavailable)
        check(minimal.line == "event=system_ui_read_failed operation=observe stage=context reason=unavailable", "read_exact_minimal")
        let full = SystemUIReadDiagnostic(operation: .verify, stage: .nodeActions, reason: .axError,
            axCode: -25200, attribute: .other, nodes: 512, depth: 12, count: 512)
        check(full.line == "event=system_ui_read_failed operation=verify stage=node_actions reason=ax_error ax_code=-25200 attribute=other nodes=512 depth=12 count=512", "read_exact_full")
        for (name, maximum) in [("nodes", 512), ("depth", 12), ("count", 512)] {
            for value in [Int.min, -1, 0, maximum, maximum + 1, Int.max] {
                let diagnostic = SystemUIReadDiagnostic(operation: .observe, stage: .treeLimit, reason: .limit,
                    nodes: name == "nodes" ? value : nil,
                    depth: name == "depth" ? value : nil,
                    count: name == "count" ? value : nil)
                let parsed = read(diagnostic)
                check(parsed[name] == ((0...maximum).contains(value) ? String(value) : nil), "read_counter_bounds")
            }
        }
        let stages: [SystemUIReadDiagnostic.Stage] = [.context, .attribute, .treeRead, .treeLimit,
            .nodeRole, .nodeActions, .checkbox, .text, .scroll, .nodeState,
            .parents, .publish, .lease, .goal, .roleRelation, .postcondition]
        let attributes: [SystemUIReadDiagnostic.Attribute] = [.focusedWindow, .role, .title,
            .description, .enabled, .visible, .focused, .expanded, .value, .subrole,
            .protectedContent, .url, .document, .children, .visibleChildren, .other]
        let readReasons: [SystemUIReadDiagnostic.Reason] = [.unavailable, .axError, .invalidType,
            .missingValue, .limit, .duplicate, .invalidMetadata, .expired]
        for stage in stages {
            for reason in readReasons {
                for attribute in attributes {
                    let diagnostic = SystemUIReadDiagnostic(operation: .observe, stage: stage,
                        reason: reason, attribute: attribute)
                    check(read(diagnostic)["attribute"] == attribute.rawValue, "attribute_closed_value")
                }
            }
        }
        print("Computer task and read diagnostic formatter checks PASS")
    }
}
