"""Exploratory audit of a frozen checkpoint; no app threshold or model writes.

Reuses the user's cached logits. A fixed stratified 50/50 split of test_clean
separates temperature/retention fitting from this secondary evaluation. This is
not a new external validation cohort and does not replace the original test.
Optional corruption inference uses only five evaluation images per class.
"""
from pathlib import Path
import os
os.environ.setdefault('MPLBACKEND','Agg')
os.environ.setdefault('OMP_NUM_THREADS','4')
import json,hashlib,time,math,argparse
import numpy as np,pandas as pd
from scipy.special import logsumexp,softmax
from scipy.optimize import minimize_scalar
from scipy.ndimage import laplace
from sklearn.model_selection import train_test_split
from sklearn.metrics import roc_auc_score,roc_curve
from PIL import Image,ImageOps,ImageFilter,ImageEnhance
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent
plt.rcParams.update({'font.family':'Times New Roman','font.size':13,'axes.labelsize':13,'axes.titlesize':14,'legend.fontsize':12,'figure.facecolor':'white','axes.facecolor':'white','svg.fonttype':'none'})
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def ece(p,y):
    c=p.max(1);correct=(p.argmax(1)==y);total=0.;bins=[]
    for i in range(15):
        m=(c>i/15)&(c<=(i+1)/15)
        if m.any():
            acc=float(correct[m].mean());conf=float(c[m].mean());total+=m.mean()*abs(acc-conf)
            bins.append(dict(n=int(m.sum()),confidence=conf,accuracy=acc))
    return float(total),bins
def metrics(z,y,T=1.):
    p=softmax(z/T,axis=1);ec,bins=ece(p,y);correct=(p.argmax(1)==y)
    nll=float(np.mean(logsumexp(z/T,axis=1)-z[np.arange(len(y)),y]/T))
    brier=float(np.mean(np.sum((p-np.eye(z.shape[1])[y])**2,axis=1)))
    order=np.argsort(-p.max(1),kind='stable');risk=1-np.cumsum(correct[order])/np.arange(1,len(y)+1)
    return dict(n=len(y),accuracy=float(correct.mean()),mean_confidence=float(p.max(1).mean()),ece=ec,nll=nll,brier=brier,aurc=float(np.mean(risk)),bins=bins)
def main(robustness):
    tic=time.perf_counter();rawpath=ROOT/'outputs/raw.npz';manifest=ROOT/'manifest.csv';ckpt=ROOT/'models/student_b0.pth'
    frozen={str(p):sha(p) for p in [rawpath,manifest,ckpt,ROOT/'outputs/per_image.csv']}
    d=np.load(rawpath,allow_pickle=False);df=pd.read_csv(manifest).set_index('path').loc[d['paths']].reset_index()
    z=d['logits'].astype('float64');names=json.loads((ROOT/'models/class_names.json').read_text(encoding='utf-8'))
    if isinstance(names,dict):names=names.get('class_names') or names.get('classes') or names.get('labels')
    y=df.label.map({n:i for i,n in enumerate(names)}).fillna(-1).astype(int).to_numpy();ididx=np.flatnonzero(df.tier.eq('test_clean'))
    assert len(ididx)==994 and np.all(y[ididx]>=0) and len(names)==31
    cal,ev=train_test_split(ididx,test_size=.5,random_state=42,stratify=y[ididx])
    fit=minimize_scalar(lambda lT:np.mean(logsumexp(z[cal]/np.exp(lT),axis=1)-z[cal,y[cal]]/np.exp(lT)),bounds=(math.log(.05),math.log(10)),method='bounded',options={'xatol':1e-8})
    assert fit.success;T=float(np.exp(fit.x));p=softmax(z,axis=1);pt=softmax(z/T,axis=1);energy=logsumexp(z,axis=1)
    assert np.array_equal(p.argmax(1),pt.argmax(1))
    split=df[['path','tier','label']].copy();split['secondary_split']='external'
    split.loc[cal,'secondary_split']='calibration';split.loc[ev,'secondary_split']='evaluation';split.to_csv(OUT/'split.csv',index=False,encoding='utf-8-sig')
    out=dict(protocol='exploratory_secondary_split_of_original_test',seed=42,calibration_n=len(cal),evaluation_n=len(ev),T=T,
      source_hashes=frozen,external_validation=False,fit_uses_ood=False,checkpoint_changed=False,app_threshold_changed=False,
      original_test=metrics(z[ididx],y[ididx]),evaluation_uncalibrated=metrics(z[ev],y[ev]),evaluation_temperature=metrics(z[ev],y[ev],T),
      calibration_uncalibrated=metrics(z[cal],y[cal]),calibration_temperature=metrics(z[cal],y[cal],T),ood=[],selective=[])
    scores={'MSP':p.max(1),'Energy':energy,'MSP sau hiệu chỉnh':pt.max(1)}
    groups={'Ảnh ngoài da':np.flatnonzero(df.tier.eq('ood_nonskin')),'Da lành':np.flatnonzero(df.tier.eq('self_normal')),'PAD-UFES-20':np.flatnonzero(df.tier.eq('pad_ufes'))}
    for sname,score in scores.items():
        threshold=float(np.percentile(score[cal],5))
        for g,ids in groups.items():
            retained=ids[score[ids]>=threshold];valid=retained[y[retained]>=0]
            out['ood'].append(dict(method=sname,group=g,n=len(ids),threshold=threshold,id_retention=float((score[ev]>=threshold).mean()),
              auroc=float(roc_auc_score(np.r_[np.ones(len(ev)),np.zeros(len(ids))],np.r_[score[ev],score[ids]])),
              rejection=float((score[ids]<threshold).mean()),retained_n=len(retained),retained_accuracy=float((p[valid].argmax(1)==y[valid]).mean()) if len(valid) else None))
    for method,probs in [('MSP',p),('Temperature scaling',pt)]:
        for target in [1.,.95,.9,.8,.7,.6,.5]:
            threshold=-np.inf if target==1 else float(np.quantile(probs[cal].max(1),1-target))
            keep=ev[probs[ev].max(1)>=threshold]
            out['selective'].append(dict(method=method,target_retention=target,threshold=None if not np.isfinite(threshold) else threshold,n=len(keep),coverage=len(keep)/len(ev),
              accuracy=float((probs[keep].argmax(1)==y[keep]).mean()) if len(keep) else None))
    # Genuine ROC curves, without treating the exploratory threshold as deployed.
    fig,axes=plt.subplots(1,2,figsize=(11,4.4),constrained_layout=True)
    for ax,(g,ids) in zip(axes,list(groups.items())[:2]):
        for sn,col in [('MSP','#4b6f68'),('Energy','#8c6570')]:
            fpr,tpr,_=roc_curve(np.r_[np.ones(len(ev)),np.zeros(len(ids))],np.r_[scores[sn][ev],scores[sn][ids]])
            au=roc_auc_score(np.r_[np.ones(len(ev)),np.zeros(len(ids))],np.r_[scores[sn][ev],scores[sn][ids]])
            ax.plot(fpr,tpr,label=f'{sn}: {au:.3f}',color=col,lw=2)
        ax.plot([0,1],[0,1],color='#aaa',lw=1,ls='--');ax.set(xlabel='Tỷ lệ chấp nhận OOD',ylabel='Tỷ lệ giữ ảnh ID',title=g,xlim=(0,1),ylim=(0,1.01));ax.legend(loc='lower right');ax.grid(alpha=.15)
    fig.savefig(OUT/'ood-roc.png',dpi=220);fig.savefig(OUT/'ood-roc.svg');plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(11,4.4),constrained_layout=True)
    for temp,label,col in [(1.,'Chưa hiệu chỉnh','#8c6570'),(T,'Temperature scaling','#4b6f68')]:
        mm=metrics(z[ev],y[ev],temp);axes[0].plot([b['confidence'] for b in mm['bins']],[b['accuracy'] for b in mm['bins']],'o-',label=label,color=col)
        pp=softmax(z[ev]/temp,axis=1);corr=(pp.argmax(1)==y[ev]);order=np.argsort(-pp.max(1),kind='stable');risk=1-np.cumsum(corr[order])/np.arange(1,len(ev)+1)
        axes[1].plot(np.arange(1,len(ev)+1)/len(ev),risk,label=label,color=col,lw=2)
    axes[0].plot([0,1],[0,1],color='#aaa',ls='--',lw=1);axes[0].set(xlabel='Confidence trung bình',ylabel='Tỷ lệ dự đoán đúng',xlim=(0,1),ylim=(0,1.03));axes[1].set(xlabel='Tỷ lệ giữ lại',ylabel='Tỷ lệ sai trên ảnh giữ lại',xlim=(0,1),ylim=(0,.2))
    for ax in axes:ax.grid(alpha=.15);ax.legend()
    fig.savefig(OUT/'calibration-selective.png',dpi=220);fig.savefig(OUT/'calibration-selective.svg');plt.close(fig)
    if robustness:
        import torch,timm
        torch.set_num_threads(4);torch.manual_seed(42);np.random.seed(42)
        device='cuda' if torch.cuda.is_available() else 'cpu'
        model=timm.create_model('efficientnet_b0',pretrained=False,num_classes=31)
        sd=torch.load(ckpt,map_location='cpu',weights_only=True)
        for key in ['state_dict','model','model_state_dict']:
            if isinstance(sd,dict) and key in sd:sd=sd[key];break
        model.load_state_dict({k.removeprefix('module.'):v for k,v in sd.items()},strict=True);model.eval().to(device)
        rng=np.random.default_rng(42);sample=np.concatenate([rng.choice(ev[y[ev]==k],size=min(5,(y[ev]==k).sum()),replace=False) for k in range(31)])
        base=[]
        for idx in sample:
            with Image.open(ROOT/df.loc[idx,'path']) as im:base.append(ImageOps.exif_transpose(im).convert('RGB').resize((224,224),Image.Resampling.BILINEAR))
        cond=[('Ảnh gốc',0,0.)]+[(name,s,value) for name,vals in [('Mờ Gaussian',[.7,1.4,2.1]),('Giảm sáng',[.7,.4,.2]),('Nhiễu Gaussian',[8.,16.,32.])] for s,value in enumerate(vals,1)]
        results=[];allrows=[];clean_pred=None
        if device=='cuda':torch.cuda.reset_peak_memory_stats()
        mean=np.array([.485,.456,.406]);std=np.array([.229,.224,.225])
        for name,severity,value in cond:
            arrays=[];qualities=[]
            for j,im in enumerate(base):
                if name=='Mờ Gaussian':im=im.filter(ImageFilter.GaussianBlur(value))
                elif name=='Giảm sáng':im=ImageEnhance.Brightness(im).enhance(value)
                elif name=='Nhiễu Gaussian':
                    noise=np.random.default_rng(42000+severity*1000+j).normal(0,value,(224,224,3));im=Image.fromarray(np.clip(np.asarray(im).astype(float)+noise,0,255).astype(np.uint8))
                a=np.asarray(im,dtype=np.float32);gray=np.asarray(im.convert('L'),dtype=float)
                qualities.append((float(laplace(gray).var()),float((gray<10).mean()),float((gray>245).mean())))
                arrays.append(((a/255.-mean)/std).transpose(2,0,1).astype(np.float32))
            logits=[];begin=time.perf_counter()
            with torch.inference_mode():
                for at in range(0,len(arrays),16):logits.append(model(torch.from_numpy(np.stack(arrays[at:at+16])).to(device)).float().cpu().numpy())
            logits=np.concatenate(logits);prob=softmax(logits,axis=1);pred=prob.argmax(1)
            if clean_pred is None:
                clean_pred=pred;assert np.array_equal(clean_pred,p[sample].argmax(1)), 'Cached/current inference disagreement; stop the corruption comparison.'
            qq=np.array(qualities)
            results.append(dict(condition=name,severity=severity,value=value,n=len(sample),accuracy=float((pred==y[sample]).mean()),agreement=float((pred==clean_pred).mean()),confidence=float(prob.max(1).mean()),laplacian_variance_median=float(np.median(qq[:,0])),dark_fraction_median=float(np.median(qq[:,1])),bright_fraction_median=float(np.median(qq[:,2])),seconds=time.perf_counter()-begin))
            for j,idx in enumerate(sample):allrows.append(dict(path=df.loc[idx,'path'],condition=name,severity=severity,target=int(y[idx]),prediction=int(pred[j]),confidence=float(prob[j].max()),laplacian_variance=qualities[j][0],dark_fraction=qualities[j][1],bright_fraction=qualities[j][2]))
            print(name,severity,'n',len(sample),'acc',round(results[-1]['accuracy'],4),flush=True)
        out['robustness']=results;out['robustness_device']=device;out['robustness_scope']='5 evaluation images per class; synthetic degradation only; not all 994 images'
        out['gpu_peak_allocated_mib']=torch.cuda.max_memory_allocated()/1024**2 if device=='cuda' else None
        pd.DataFrame(allrows).to_csv(OUT/'robustness-per-image.csv',index=False,encoding='utf-8-sig')
        fig,axes=plt.subplots(1,2,figsize=(11,4.4),constrained_layout=True)
        colors=['#4b6f68','#987955','#77618a']
        for (name,_),color in zip([('Mờ Gaussian',None),('Giảm sáng',None),('Nhiễu Gaussian',None)],colors):
            group=[results[0]]+[r for r in results if r['condition']==name]
            axes[0].plot(range(4),[r['accuracy']*100 for r in group],'o-',label=name,color=color)
            axes[1].plot(range(4),[r['laplacian_variance_median'] for r in group],'o-',label=name,color=color)
        axes[0].set(xlabel='Mức biến đổi',ylabel='Accuracy (%)',ylim=(0,100),xticks=[0,1,2,3]);axes[1].set(xlabel='Mức biến đổi',ylabel='Trung vị phương sai Laplacian',yscale='log',xticks=[0,1,2,3])
        for ax in axes:ax.legend();ax.grid(alpha=.15)
        fig.savefig(OUT/'robustness-iqa.png',dpi=220);fig.savefig(OUT/'robustness-iqa.svg');plt.close(fig)
        del model
        if device=='cuda':torch.cuda.empty_cache()
    for name,h in frozen.items():assert sha(Path(name))==h,'Research input changed'
    out['seconds_total']=time.perf_counter()-tic
    (OUT/'results.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:out[k] for k in ['T','calibration_n','evaluation_n','evaluation_uncalibrated','evaluation_temperature','seconds_total']},ensure_ascii=False,indent=2),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--robustness',action='store_true');a=p.parse_args();main(a.robustness)
