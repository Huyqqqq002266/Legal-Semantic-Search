"""Explicit one-time download; never called by RUN.cmd."""
import argparse
from pathlib import Path
from huggingface_hub import snapshot_download
def main():
    p=argparse.ArgumentParser();p.add_argument('--cache',type=Path,required=True);a=p.parse_args();root=a.cache.resolve()
    dense='5617a9f61b028005a4858fdac845db406aefb181';rerank='953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e'
    snapshot_download('BAAI/bge-m3',revision=dense,cache_dir=str(root/'hub'),token=False,ignore_patterns=['*.onnx','onnx/*','*.bin'])
    path=root/'reranker'/rerank
    snapshot_download('BAAI/bge-reranker-v2-m3',revision=rerank,local_dir=str(path),token=False,ignore_patterns=['*.onnx','onnx/*','*.bin'])
    print('HF_HOME='+str(root));print('VTLS_RERANKER_SNAPSHOT='+str(path))
if __name__=='__main__':main()
