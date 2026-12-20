import sys, os, tr_native as T, rv_emit, rv_batch, rvc
from rv32 import assemble
from hal_model import HAL, MEMSIZE
def run(src_tr, data, limit=20_000_000):
    h=HAL(open('tr-rv32.hal').read()+src_tr); h.translate_all()
    body=rv_emit.code_text(h)+'\n'+rv_emit.RUNTIME
    code,_=assemble(rv_emit.driver_text(h.table['tm'],[len(data)])+'\n'+body, rv_emit.CODE_AT)
    open('/tmp/d.elf','wb').write(rv_batch.elf([(rv_emit.CODE_AT,code),(rv_emit.MEM_AT,bytes(MEMSIZE)),(T.INPUT_AT,data)]))
    os.environ['RVEMU_DUMP']='/tmp/d.mem'
    try: return rvc.run_elf('/tmp/d.elf', limit=limit)
    except Exception as e: return str(e)
