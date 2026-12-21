"""Run ATLAS voice interaction checks without opening a physical microphone."""
import argparse
from playwright.sync_api import expect, sync_playwright


def check(port):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True,
                                     args=["--use-fake-device-for-media-stream"])
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script("""
          window.played=[];
          Object.defineProperty(window,'speechSynthesis',{value:{
            getVoices:()=>[{name:'Remote',lang:'en-US',voiceURI:'cloud',localService:false},
              {name:'Local',lang:'en-US',voiceURI:'test',localService:true}],
            addEventListener(){},cancel(){},speak(u){window.played.push(u);}
          }});
          window.SpeechSynthesisUtterance=class{constructor(text){this.text=text;}};
          window.tracks=[];
          navigator.mediaDevices.getUserMedia=async()=>{
            if(window.deny)throw new DOMException('blocked','NotAllowedError');
            const track={stop(){this.stopped=true;}};
            window.tracks.push(track);
            return {getTracks:()=>[track],getAudioTracks:()=>[track]};
          };
          window.AudioContext=class{
            async resume(){} async close(){}
            createMediaStreamSource(){return {connect(){},disconnect(){}};}
            createScriptProcessor(){return {connect(){},disconnect(){}};}
          };
        """)
        page.goto(f"http://127.0.0.1:{port}/")
        page.evaluate("""()=>{state.online=true;window.sent=[];
          enqueue=body=>{sent.push(body);return Promise.resolve(true);};
        }""")
        page.click(".voice-settings summary")
        assert page.locator("#local-voice option").count() == 1
        page.fill("#wake-phrase", "Hello Orbit")
        page.click("#voice-panel")
        expect(page.locator("#voice-mini")).to_be_visible()
        page.click("#mini-hands")
        expect(page.locator("#mini-status")).to_contain_text("Hello Orbit")
        page.evaluate("dropCapture();handleSpeech(handsSession,'Hey Atlas, wrong name')")
        assert not page.evaluate("sent.length")
        page.evaluate("handleSpeech(handsSession,'Hello, Orbit! What is a tree?')")
        assert page.evaluate("sent[0].question") == "What is a tree?"
        page.evaluate("speakReply('Hello there')")
        assert page.evaluate("played[0].voice.voiceURI") == "test"
        page.click("#mini-talk")
        assert page.evaluate("!playback && !!capture")
        page.evaluate("played[0].onend();dropCapture();handleSpeech(handsSession,'Hello Orbit, stop listening.')")
        assert page.evaluate("!handsSession && !capture")
        page.click("#voice-expand")
        page.check("#voice-follow")
        page.check("#voice-barge")
        page.click("#hands")
        page.evaluate("dropCapture();speakReply('Test interruption')")
        assert page.evaluate("capture.monitor")
        page.evaluate("""()=>{for(let i=0;i<6;i++)processAudio(capture,new Float32Array(2048).fill(.15),48000);}""")
        assert page.evaluate("!playback && capture.heard && capture.follow")
        page.evaluate("dropCapture();speakReply('Test follow-up');played.at(-1).onend()")
        assert page.evaluate("followUntil>Date.now()")
        page.evaluate("handleSpeech(handsSession,'Next question',true)")
        assert page.evaluate("sent.at(-1).question") == "Next question"
        page.click("#stop-voice")
        page.evaluate("window.deny=true")
        page.click("#hands")
        expect(page.locator("#voice-status")).to_contain_text("permission denied")
        assert page.evaluate("!handsSession && tracks.every(t=>t.stopped)")
        page.evaluate("window.deny=false")
        page.keyboard.press("Control+Shift+Space")
        expect(page.locator("#mic")).to_have_attribute("aria-pressed", "true")
        page.evaluate("""()=>{const c=capture;
           api=async(path)=>path.startsWith('/api/voice')?{job_id:'test'}:
              {status:'done',result:{text:'should be discarded'}};
           processAudio(c,new Float32Array(5000).fill(.05),16000);
           finishRecording(c);stopVoice();}""")
        assert not page.input_value("#question")
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    check(parser.parse_args().port)
    print("Voice assistant browser checks passed.")
