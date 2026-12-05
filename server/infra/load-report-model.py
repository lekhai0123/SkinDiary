"""Explicit reproducible LM Studio load configuration for the report machine."""
import lmstudio as lms

CONFIG={'contextLength':8192,'gpu':{'ratio':1.0},'evalBatchSize':512,
        'flashAttention':True,'offloadKVCacheToGpu':True}

if __name__=='__main__':
    model=lms.llm('gemma-4-e2b-it',config=CONFIG)
    print(model.get_load_config())
