"""把幾張截圖拼成一張：python tools/sheet.py 輸出.png 欄數 圖1 圖2…"""
import sys; from PIL import Image
o_,cols,*n=sys.argv[1:]; cols=int(cols); a=[Image.open(x).convert('RGB') for x in n]; w=max(x.width for x in a); h=max(x.height for x in a)
o=Image.new('RGB',(w*cols,h*-(-len(a)//cols)),(90,90,90))
for i,x in enumerate(a): o.paste(x,((i%cols)*w,(i//cols)*h))
o.save(o_)
