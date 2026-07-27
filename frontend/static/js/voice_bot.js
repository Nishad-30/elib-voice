/**
 * voice_bot.js
 *
 * Click-to-speak voice bot with:
 *  - Voice Activity Detection (VAD) — auto-stops when user goes silent
 *  - Smart routing — distinguishes site commands from chatbot conversation
 *  - Real-time waveform animation while listening
 *  - Transcript + response bubbles showing what was heard and said
 */

const VoiceBot = {

    // ── State ─────────────────────────────────────────────────
    state: "idle",       // idle | listening | thinking | speaking
    isContinuous: sessionStorage.getItem("vb_continuous") === "true", // persist across pages
    mediaRecorder: null,
    audioChunks:   [],
    stream:        null,
    audioContext:  null,
    analyser:      null,
    vadTimer:      null,
    animFrame:     null,
    recordingStart: 0,

    // ── VAD Config ─────────────────────────────────────────────
    VAD_SILENCE_THRESHOLD:   25,   // RMS below this = silence (0-255) - increased for noisy environments
    VAD_SILENCE_DURATION_MS: 500,  // ms of silence before auto-stop
    MIN_RECORDING_MS:        600,  // don't stop before this many ms
    MAX_RECORDING_MS:        7000, // force stop after 7 seconds if no silence detected

    // ── Page awareness ─────────────────────────────────────────
    get currentPage() {
        return document.body?.dataset?.page || "unknown";
    },

    getPageContext() {
        try { return window._pageContext ? window._pageContext() : {}; }
        catch(e) { return {}; }
    },

    // ══════════════════════════════════════════════════════════
    //  PUBLIC: mic button click handler
    // ══════════════════════════════════════════════════════════
    async handleMicClick() {
        if (this.isContinuous) {
            this.isContinuous = false;
            sessionStorage.removeItem("vb_continuous");
            this.stopListening(true); // force full stop
        } else {
            this.isContinuous = true;
            sessionStorage.setItem("vb_continuous", "true");
            await this.startListening();
        }
    },

    // ══════════════════════════════════════════════════════════
    //  START LISTENING
    // ══════════════════════════════════════════════════════════
    async startListening() {
        if (this.state !== "idle") return;

        if (!this.stream) {
            try {
                this.stream = await navigator.mediaDevices.getUserMedia({
                    audio: {
                        echoCancellation: true,
                        noiseSuppression: true,
                        sampleRate: 16000
                    }
                });
            } catch(e) {
                this.showToast("Microphone access denied. Please allow microphone access.");
                this.isContinuous = false;
                return;
            }

            // Web Audio API for VAD
            this.audioContext = new (window.AudioContext || window.webkitAudioContext)();
            const source      = this.audioContext.createMediaStreamSource(this.stream);
            this.analyser     = this.audioContext.createAnalyser();
            this.analyser.fftSize = 256;
            source.connect(this.analyser);
        }

        // MediaRecorder for audio capture
        this.audioChunks    = [];
        const mimeType      = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
                              ? "audio/webm;codecs=opus" : "audio/webm";
        this.mediaRecorder  = new MediaRecorder(this.stream, { mimeType });

        this.mediaRecorder.ondataavailable = e => {
            if (e.data.size > 0) this.audioChunks.push(e.data);
        };
        this.mediaRecorder.onstop = () => this.onRecordingStopped();
        this.mediaRecorder.start(100);  // collect every 100ms

        this.recordingStart = Date.now();
        this.setState("listening");
        this.startVAD();
    },

    // ══════════════════════════════════════════════════════════
    //  VAD LOOP
    // ══════════════════════════════════════════════════════════
    startVAD() {
        const data = new Uint8Array(this.analyser.frequencyBinCount);

        const tick = () => {
            if (this.state !== "listening") return;

            this.analyser.getByteFrequencyData(data);

            // RMS energy
            const rms     = Math.sqrt(data.reduce((s,v) => s + v*v, 0) / data.length);
            const elapsed = Date.now() - this.recordingStart;

            // Animate waveform
            this.animateWaveform(data);

            if (rms < this.VAD_SILENCE_THRESHOLD && elapsed > this.MIN_RECORDING_MS) {
                if (!this.vadTimer) {
                    this.vadTimer = setTimeout(() => {
                        if (this.state === "listening") this.stopRecordingChunk();
                    }, this.VAD_SILENCE_DURATION_MS);
                }
            } else {
                // Voice detected — cancel pending stop
                if (this.vadTimer) { clearTimeout(this.vadTimer); this.vadTimer = null; }
                
                // Force stop if it's been recording for too long (e.g. background noise preventing silence)
                if (elapsed > this.MAX_RECORDING_MS) {
                    if (this.state === "listening") this.stopRecordingChunk();
                }
            }

            this.animFrame = requestAnimationFrame(tick);
        };

        this.animFrame = requestAnimationFrame(tick);
    },

    // ══════════════════════════════════════════════════════════
    //  STOP / CHUNK LOGIC
    // ══════════════════════════════════════════════════════════
    stopRecordingChunk() {
        if (this.vadTimer)  { clearTimeout(this.vadTimer); this.vadTimer = null; }
        if (this.animFrame) { cancelAnimationFrame(this.animFrame); this.animFrame = null; }
        if (this.mediaRecorder?.state !== "inactive") this.mediaRecorder.stop();
        this.resetWaveform();
    },

    stopListening(fullStop = false) {
        this.stopRecordingChunk();
        if (fullStop) {
            this.stream?.getTracks().forEach(t => t.stop());
            if (this.audioContext?.state !== "closed") this.audioContext.close();
            this.stream = null;
            this.audioContext = null;
            this.setState("idle");
        }
    },

    // ══════════════════════════════════════════════════════════
    //  SEND TO BACKEND
    // ══════════════════════════════════════════════════════════
    async onRecordingStopped() {
        if (!this.audioChunks.length) { this.resumeIfContinuous(); return; }

        const blob = new Blob(this.audioChunks, { type: "audio/webm" });

        // Ignore recordings that are too short to contain real speech
        if (blob.size < 2000) { this.resumeIfContinuous(); return; }

        this.setState("thinking");

        const fd = new FormData();
        fd.append("audio",        blob, "voice.webm");
        fd.append("current_page", this.currentPage);
        fd.append("page_context", JSON.stringify(this.getPageContext()));
        if (this.isContinuous) fd.append("continuous_mode", "true");

        try {
            const res = await Auth.api("POST", "/api/voice-bot/process/", fd, true);
            if (!res) { this.resumeIfContinuous(); return; }

            const data = await res.json();
            
            // In continuous mode, if action is "ignored", we do nothing.
            if (data.action !== "ignored") {
                await this.executeAction(data);
            }

        } catch(e) {
            console.error("Voice bot error:", e);
            this.showToast("Something went wrong. Please try again.");
        } finally {
            this.resumeIfContinuous();
        }
    },

    resumeIfContinuous() {
        if (this.isContinuous) {
            this.setState("idle");
            setTimeout(() => this.startListening(), 100);
        } else {
            this.setState("idle");
        }
    },

    // ══════════════════════════════════════════════════════════
    //  EXECUTE ACTION
    // ══════════════════════════════════════════════════════════
    async executeAction(result) {
        // Show what was heard
        if (result.transcript) this.showTranscript(result.transcript);

        // Show what the bot will say/do
        if (result.speak_text) this.showResponse(result.speak_text);

        // Speak the response
        if (result.audio_url) {
            this.setState("speaking");
            await this.playAudio(result.audio_url);
        }

        // Then perform the action
        switch(result.action) {
            case "navigate":
                if (result.target_url) window.location.href = result.target_url;
                break;

            case "search_books": {
                const query = result.params?.query || "";
                if (this.currentPage === "usp") {
                    const inp = document.getElementById("search-input");
                    if (inp) {
                        inp.value = query;
                        const form = document.getElementById("search-form");
                        if (form) form.dispatchEvent(new Event("submit", { bubbles: true }));
                        else if (window.doSearch) doSearch(null);
                    }
                } else {
                    window.location.href = `/search/?q=${encodeURIComponent(query)}`;
                }
                break;
            }

            case "control_playback":
                window.dispatchEvent(
                    new CustomEvent("vb:playback", { detail: result.params })
                );
                break;

            case "fill_chatbot":
                window._pendingChatQuery = result.params?.query;
                window.location.href = "/chatbot/";
                break;

            case "save_book":
                window.dispatchEvent(
                    new CustomEvent("vb:save", { detail: result.params })
                );
                break;

            case "open_chatbot_inline":
                // Chatbot answered inline — no navigation needed, already spoken
                break;

            case "speak_only":
                // Already spoken above — nothing else to do
                break;
        }
    },

    // ══════════════════════════════════════════════════════════
    //  AUDIO PLAYBACK
    // ══════════════════════════════════════════════════════════
    playAudio(url) {
        return new Promise(resolve => {
            if (!url) { resolve(); return; }
            const a = new Audio(url);
            a.onended = resolve;
            a.onerror = resolve;
            a.play().catch(resolve);
        });
    },

    // ══════════════════════════════════════════════════════════
    //  UI STATE MACHINE
    // ══════════════════════════════════════════════════════════
    setState(newState) {
        this.state = newState;
        const btn      = document.getElementById("vb-mic-btn");
        const label    = document.getElementById("vb-state-label");
        const waveWrap = document.getElementById("vb-wave-wrap");
        const thinking = document.getElementById("vb-thinking");

        if (!btn) return;

        btn.className = "w-12 h-12 rounded-full flex items-center justify-center transition-all duration-200 hover:scale-105 focus:outline-none";

        if (waveWrap) waveWrap.classList.add("hidden");
        if (thinking)  thinking.classList.add("hidden");

        switch(newState) {
            case "idle":
                btn.classList.add("bg-gray-100", "border", "border-gray-200", "shadow-sm", "text-gray-500");
                if (label) label.textContent = this.isContinuous ? "Pausing continuous..." : "Click to speak";
                break;

            case "listening":
                btn.classList.add("bg-blue-500", "text-white", "ring-4", "ring-blue-500/30", "shadow-md");
                if (label)    label.textContent = this.isContinuous ? "Continuous Listening…" : "Listening…";
                if (waveWrap) waveWrap.classList.remove("hidden");
                break;

            case "thinking":
                btn.classList.add("bg-purple-100", "text-purple-600", "border", "border-purple-200", "animate-pulse");
                if (label)    label.textContent = "Thinking…";
                if (thinking) thinking.classList.remove("hidden");
                break;

            case "speaking":
                btn.classList.add("bg-green-100", "text-green-600", "border", "border-green-200");
                if (label) label.textContent = "Speaking…";
                break;
        }
    },

    // ══════════════════════════════════════════════════════════
    //  WAVEFORM
    // ══════════════════════════════════════════════════════════
    animateWaveform(dataArray) {
        const bars = document.querySelectorAll(".vb-bar");
        if (!bars.length) return;
        const step = Math.floor(dataArray.length / bars.length);
        bars.forEach((bar, i) => {
            const v = dataArray[i * step] || 0;
            bar.style.height = Math.max(4, Math.min(32, (v / 255) * 40)) + "px";
        });
    },

    resetWaveform() {
        document.querySelectorAll(".vb-bar").forEach(b => b.style.height = "4px");
    },

    // ══════════════════════════════════════════════════════════
    //  BUBBLES — show transcript + response
    // ══════════════════════════════════════════════════════════
    _bubbleTimers: {},

    showTranscript(text) {
        if (!text) return;
        const el = document.getElementById("vb-transcript-bubble");
        if (!el) return;
        el.textContent = `"${text}"`;
        el.classList.remove("hidden");
        clearTimeout(this._bubbleTimers.transcript);
        this._bubbleTimers.transcript = setTimeout(() => el.classList.add("hidden"), 5000);
    },

    showResponse(text) {
        if (!text) return;
        const el = document.getElementById("vb-response-bubble");
        if (!el) return;
        el.textContent = text.length > 120 ? text.slice(0, 120) + "…" : text;
        el.classList.remove("hidden");
        clearTimeout(this._bubbleTimers.response);
        this._bubbleTimers.response = setTimeout(() => el.classList.add("hidden"), 6000);
    },

    showToast(msg) {
        const t = document.getElementById("vb-toast");
        if (!t) return;
        t.textContent = msg;
        t.classList.remove("opacity-0");
        clearTimeout(this._bubbleTimers.toast);
        this._bubbleTimers.toast = setTimeout(() => t.classList.add("opacity-0"), 3500);
    }
};

// ── Init ──────────────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", () => {
    const btn = document.getElementById("vb-mic-btn");
    if (btn) btn.addEventListener("click", () => VoiceBot.handleMicClick());
    
    // Resume continuous mode across page navigation
    if (VoiceBot.isContinuous) {
        VoiceBot.setState("idle");
        // small delay to let page settle before grabbing mic
        setTimeout(() => VoiceBot.startListening(), 300);
    } else {
        VoiceBot.setState("idle");
    }
});
