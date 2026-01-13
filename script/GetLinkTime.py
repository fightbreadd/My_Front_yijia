from datetime import datetime
import sys
import os
import pandas as pd


ACC_DICT = {
    "02709900344201": 23,
    "02709900326501": 3,
}

def NanoToHHMMSS(nanoseconds):
    s = nanoseconds // 1_000_000_000
    h, r = divmod(s, 3600)
    h = h % 24 + 8
    m, s = divmod(r, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def GetLink(logfile):
    if not os.path.exists(logfile):
        print(f"{logfile} not exist")
        return
    SymbleTest = ["000001", "600000"]
    OrdDict = {}
    file = open(logfile, "r", encoding='gbk', errors='ignore')
    for line in file.readlines():
        if line.find("[LOGIN]") > 0:
            Acc = line.split("LogonID=")[1].split(",")[0]
            Accid = ACC_DICT[Acc] if Acc in ACC_DICT.keys() else Acc
        if line.find("[Rigist]") > 0:
            Code = line.split("code:")[1].split("\t")[0]
            if Code in SymbleTest:
                continue
            LocalID = line.split("local_id=")[1].split("\t")[0]
            ApiNs   = line.split("Send_ed=")[1].split("\t")[0]
            Key     = Code + "_" + LocalID
            if Key in OrdDict.keys():
                OrdDict[Key]["ApiNs"] = ApiNs
            else:
                OrdDict[Key] = {"id": Accid, "code": Code, "local_id": LocalID, "ApiNs": ApiNs}
        if line.find("find_buy") > 0:
            if line.find("skip") > 0:
                continue
            Code = line.split("[find_buy]")[1].split("\t")[0]
            if Code in SymbleTest:
                continue
            LocalID = line.split("local_id=")[1].split("\t")[0]
            Seq     = line.split("seq=")[1].split("\t")[0]
            Key     = Code + "_" + LocalID
            if Key in OrdDict.keys():
                OrdDict[Key]["Seq"] = Seq
            else:
                OrdDict[Key] = {"id": Accid, "code": Code, "local_id": LocalID, "Seq": Seq}
        if line.find("[EX_ACPT]") > 0:
            Code = line.split("code=")[1].split(",")[0]
            if Code in SymbleTest:
                continue
            LocalID = line.split("local_id=")[1].split(",")[0]
            Acpt    = line.split("Stamp=")[1].split("\n")[0]
            Key     = Code + "_" + LocalID
            if Key in OrdDict.keys():
                OrdDict[Key]["AcptNs"] = Acpt
            else:
                OrdDict[Key] = {"id": Accid, "code": Code, "local_id": LocalID, "AcptNs": Acpt}

    FinalDict = {}
    for key, value in OrdDict.items():
        if len(value) < len(["id", "code", "local_id", "ApiNs", "Seq", "AcptNs"]):
            continue
        Key = value["code"] + "_" + value["Seq"]
        FinalDict[Key] = value

    return FinalDict


def GetWTtime(orbookfile, OrdDict):
    if not os.path.exists(orbookfile):
        print(f"{orbookfile} not exist")
        return
    file = open(orbookfile, "r", encoding='gbk', errors='ignore')
    for line in file.readlines():
        sp = line.split("\t")
        WTsig = sp[3]
        if WTsig != "1" and WTsig != "A":
            continue
        # Code + "_" + Seq
        # SZ
        Key = sp[2] + "_" + sp[7]
        # SH
        # Key = sp[1] + "_" + sp[9]
        if Key in OrdDict.keys():
            FindNs = sp[0].split(" ")[1]
            OrdDict[Key]["FindNs"] = FindNs
        
    return OrdDict

                      
def main():
    if len(sys.argv) > 1:
        Date = sys.argv[1]
    else:
        Date = datetime.now().strftime("%Y%m%d")

    log_file = f"./log/{Date}.log"

    OrdDict = GetLink(log_file)

    orbook_file = f"./data/savedata/{Date}orbook.txt"

    LinkDict = GetWTtime(orbook_file, OrdDict)

    LinkList = []
    for key, value in LinkDict.items():
        if len(value) < len(["id", "code", "local_id", "ApiNs", "Seq", "FindNs", "AcptNs"]):
            continue
        value["time"]     = NanoToHHMMSS(int(value["ApiNs"]))
        value["AcptTime"] = round((int(value["AcptNs"]) - int(value["ApiNs"])) / 1000000, 3)
        value["LinkTime"] = round((int(value["FindNs"]) - int(value["ApiNs"])) / 1000000, 3)
        LinkList.append(value)

    df = pd.DataFrame(LinkList)
    df.to_csv("./MongoDB/LinkData.csv", encoding="gbk")


if __name__ == '__main__':
    main()