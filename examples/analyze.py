"""Run after explicit resource provisioning; no history database is written."""
from ptecoach import AnalysisConfig, analyze, export_report

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("audio")
    parser.add_argument("--home")
    args = parser.parse_args()
    result = analyze(args.audio, config=AnalysisConfig(data_dir=args.home))
    export_report(result, "analysis.json")
    print(result["status"], result["transcript"])
