

// https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia
// - Prompts user for permission to use media input
// - Tracks requested types of media
// - Promise resolving to MediaStream obj
async function getMedia(providedConstraints) {
    const constraints = providedConstraints ?? {
        "audio": true,
        /*
        "video": {
            width: 1280,
            height: 720,
            resizeMode: "crop-and-scale"
        }
        */
    }
    try {
        return await navigator.mediaDevices.getUserMedia(constraints)
    } catch (e) {
        console.error(`Error: ${e.name} - ${e.message}`)
        throw new Error("Failed to get user media")
    }
}


// stream mus implement MediaStream
function playAudioStream(audioStream, audioCtx) {
    // Node operating as audio source
    // Media received from MediaStream (from WebRTC, Media Capture & Streams API)
    const srcNode = audioCtx.createMediaStreamSource(audioStream)
    const destinationNode = audioCtx.destination
    srcNode.connect(destinationNode)
}

function rms(buffer) {
    let sum = 0
    for (let i = 0; i < buffer.length; i++) {
        sum += buffer[i] * buffer[i]
    }
    return Math.sqrt(sum / buffer.length)
}

function getLevelCallback(audioStream, audioCtx) {
    const srcNode = audioCtx.createMediaStreamSource(audioStream)
    // Analyzer node provides frequency + time domain info
    const analyzerNode = audioCtx.createAnalyser()
    srcNode.connect(analyzerNode)
    const buffer = new Float32Array(analyzerNode.fftSize)

    const element = document.getElementById("level")
    function updateLevelStep() {
        analyzerNode.getFloatTimeDomainData(buffer)
        element.value = rms(buffer)
        requestAnimationFrame(updateLevelStep)
    }
    return updateLevelStep
}

function handleLocalVideo(mediaStream) {
    document.getElementById("local_video").srcObject = mediaStream
}

// document.getElementById("hangup-button").addEventListener("click", hangUpCall);
async function startLoopback(micStream, audioCtx) {
    const pc1 = new RTCPeerConnection()
    const pc2 = new RTCPeerConnection()

    // Connect candidates directly
    pc1.onicecandidate = (e) => {
        // Cancidate property = SDP describing candidate / null if no potential configurations to sugest
        console.log("pc1 candidates: ", e.candidate)
        if (e.candidate) {
            pc2.addIceCandidate(e.candidate)
                .catch((e) => console.error("pc2 error: ", e))
        }
    }
    pc2.onicecandidate = (e) => {
        console.log("pc2 candidates: ", e.candidate)
        if (e.candidate) {
            pc1.addIceCandidate(e.candidate)
                .catch((e) => console.error("pc1 error: ", e))
        }
    }

    // ontrack = received track
    pc2.ontrack = (e) => {
        const remoteStream = new MediaStream([e.track])
        window.requestAnimationFrame(getLevelCallback(remoteStream, audioCtx))
        const sinkElement = document.getElementById("sink")
        sinkElement.srcObject = remoteStream
        console.log(e.track.label)

        tapIn(remoteStream, audioCtx)
    }


    const micTrack = micStream.getAudioTracks()[0]
    pc1.addTrack(micTrack, micStream)

    pc2.onconnectionstatechange = () => {
        console.log(pc2.connectionState)
    }

    // signaling by hand
    const offer = await pc1.createOffer()
    await pc1.setLocalDescription(offer)
    await pc2.setRemoteDescription(offer)
    const answer = await pc2.createAnswer()
    await pc2.setLocalDescription(answer)
    await pc1.setRemoteDescription(answer)
}

async function tapIn(stream, audioCtx) {
    const srcNode = audioCtx.createMediaStreamSource(stream)
    await audioCtx.audioWorklet.addModule("tap-processor.js")
    const n = new AudioWorkletNode(audioCtx, "tap-processor")
    srcNode.connect(n)
    n.connect(audioCtx.destination)
    n.onprocessorerror = (e) => console.error(e)
    n.port.onmessage = (e) => console.log("seconds:", e.data)
}

async function start() {
    try {
        // Audio context https://developer.mozilla.org/en-US/docs/Web/API/AudioContext
        // = audio processing graph built from audio modules lined together (AudioNode)
        // Controls creation of nodes + execution of processing / decoding
        // One instance can be used to process different sources + pipelines concurrently
        const mediaStream = await getMedia()
        const audioCtx = new AudioContext()
        await audioCtx.resume()
        await startLoopback(mediaStream, audioCtx)
        /*
        const tracks = mediaStream.getAudioTracks()
        for (const t of tracks) {
            console.log(t.label)
        }
        const cb = getLevelCallback(mediaStream)
        window.requestAnimationFrame(cb)
        */
        // handleLocalVideo(mediaStream)
        // playAudioStream(mediaStream, audioCtx)
    } catch (e) {
        console.error(e)
    }
}
