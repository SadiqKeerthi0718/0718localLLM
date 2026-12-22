"""Exercise a running ATLAS for a bounded interval using disposable arithmetic jobs."""
import argparse
import json
import time
import urllib.request
import uuid


def check(port, seconds):
    origin=f"http://127.0.0.1:{port}"
    def request(path, body=None):
        data=json.dumps(body).encode() if body is not None else None
        req=urllib.request.Request(origin+path,data,{"Content-Type":"application/json"})
        with urllib.request.urlopen(req, timeout=15) as reply:
            return json.load(reply)
    start=time.monotonic()
    count=0
    readings=[]
    while time.monotonic()-start<seconds:
        key=uuid.uuid4().hex
        expected=(count%19+1)*7
        body={"task":"math","question":f"{count%19+1} * 7","model":"","request_id":key}
        assert request("/api/tasks",body)["job_id"]==key
        assert request("/api/tasks",body)["job_id"]==key
        for _ in range(40):
            job=request("/api/jobs/"+key)
            if job["status"]=="done":
                assert job["result"]["answer"].strip()==str(expected)
                break
            assert job["status"] in ("running","queued"),job["status"]
            time.sleep(.1)
        else:raise TimeoutError("Arithmetic job stalled")
        request("/api/discard",{"id":key})
        assert request("/api/desktop")["application"]=="ATLAS"
        if count%5==0:
            readings.append(request("/api/diagnostics")["python_mib"])
        count+=1
        time.sleep(.3)
    print(f"Stability check: {count} idempotent jobs in {time.monotonic()-start:.1f}s; Python RSS range {min(readings)}–{max(readings)} MiB.")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--seconds",type=int,default=60)
    args=parser.parse_args()
    check(args.port,args.seconds)
