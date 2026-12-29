import Foundation
import OSLog

enum TrialLog {
    enum Event: String {
        case generalOfferFailed = "general_offer_failed"
        case generalAuthorizeFailed = "general_authorize_failed"
        case appStarted = "app_started"
        case appReady = "app_ready"
        case windowVerified = "window_verified"
        case windowDenied = "window_denied"
        case windowUnknown = "window_unknown"
        case draftVerified = "draft_verified"
        case draftAlreadySet = "draft_already_set"
        case draftRejected = "draft_rejected"
        case draftUnknown = "draft_unknown"
        case planning, proposed, clarification, unsupported
        case planningFailed = "planning_failed"
        case appMissing = "app_missing"
        case appRequested = "app_requested"
        case appAcknowledged = "app_acknowledged"
        case appUnconfirmed = "app_unconfirmed"
        case started
        case speechPermissionRequested = "speech_permission_requested"
        case speechPermissionDenied = "speech_permission_denied"
        case localSpeechUnsupported = "local_speech_unsupported"
        case microphonePermissionRequested = "microphone_permission_requested"
        case microphonePermissionDenied = "microphone_permission_denied"
        case audioStarting = "audio_starting"
        case speechUnavailable = "speech_unavailable"
        case invalidAudioFormat = "invalid_audio_format"
        case audioStartFailed = "audio_start_failed"
        case listening
        case pauseElapsed = "pause_elapsed"
        case speechEmptyPartial = "speech_empty_partial"
        case speechFirstPartial = "speech_first_partial"
        case whisperFailed = "whisper_failed"
        case whisperFinal = "whisper_final"
        case speechRetry = "speech_retry"
        case speechEmptyFinal = "speech_empty_final"
        case speechFinal = "speech_final"
        case speechFailed = "speech_failed"
        case inputTooLong = "input_too_long"
        case classifierSetupFailed = "classifier_setup_failed"
        case classifierStartFailed = "classifier_start_failed"
        case classifierInputFailed = "classifier_input_failed"
        case classifierExitFailed = "classifier_exit_failed"
        case classifierInvalidOutput = "classifier_invalid_output"
        case commandAccepted = "command_accepted"
        case wrongWake = "wrong_wake"
        case missingRequest = "missing_request"
        case commandRejected = "command_rejected"
        case safariMissing = "safari_missing"
        case safariRequested = "safari_requested"
        case safariAcknowledged = "safari_acknowledged"
        case safariUnconfirmed = "safari_unconfirmed"
        case cancelled
        case cancelledAfterRequest = "cancelled_after_request"
        case timedOut = "timed_out"
        case timedOutAfterRequest = "timed_out_after_request"
    }

    private static let logger = Logger(
        subsystem: "org.computer-use-agent.samantha-voice-trial",
        category: "trial"
    )

    static func voiceLatencyLine(_ evidence: VoiceLatencyEvidence) -> String {
        func duration(_ value: Int?) -> String {
            guard let value, (0...60000).contains(value) else { return "unknown" }
            return String(value)
        }
        let attempt = (1...2147483647).contains(evidence.attempt) ? String(evidence.attempt) : "unknown"
        return "event=voice_latency attempt=\(attempt) phase=first_proposal basis=presenter_return end_of_speech=unknown asr_final_to_proposal_ms=\(duration(evidence.asrFinalToProposalMs)) window_consent_ms=\(duration(evidence.windowConsentMs)) machine_ms=\(duration(evidence.machineMs)) goal=not_proven"
    }
    static func voiceLatency(_ evidence: VoiceLatencyEvidence) {
        logger.notice("\(voiceLatencyLine(evidence), privacy: .public)")
    }

    static func systemUIReadFailed(_ diagnostic: SystemUIReadDiagnostic) {
        logger.notice("\(diagnostic.line, privacy: .public)")
    }

    static func computerTaskLine(_ result: ComputerTaskResult) -> String {
        let phase: String
        if result.status == .unsupported {
            phase = result.planCount == 0 ? "initial_observation" :
                (1...11).contains(result.planCount) ? "completion_verification" : "invalid_counter"
        } else { phase = "terminal" }
        var fields = ["event=computer_task_finished", "phase=\(phase)",
            "status=\(result.status.rawValue)", "reason=\(result.reason.rawValue)",
            "effect=\(result.effect.rawValue)"]
        for (name, value, maximum) in [("plans", result.planCount, 11),
            ("actions", result.actionCount, 10), ("observations", result.observationCount, 11),
            ("elapsed_ms", result.elapsedMs, 60000)] {
            if (0...maximum).contains(value) { fields.append("\(name)=\(value)") }
        }
        return fields.joined(separator: " ")
    }

    static func computerTaskFinished(_ result: ComputerTaskResult) {
        logger.notice("\(computerTaskLine(result), privacy: .public)")
    }

    static func browserRejected(_ diagnostic: BrowserDiagnostic, attempt: Int) {
        logger.notice("\(diagnostic.line(attempt: attempt), privacy: .public)")
    }

    static func record(_ event: Event, attempt: Int = 0, code: Int? = nil) {
        if let code {
            logger.notice("event=\(event.rawValue, privacy: .public) attempt=\(attempt, privacy: .public) code=\(code, privacy: .public)")
        } else {
            logger.notice("event=\(event.rawValue, privacy: .public) attempt=\(attempt, privacy: .public)")
        }
    }
}
