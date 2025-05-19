import akshare as ak
import pandas as pd

def get_all_concepts_stocks():
    '''
    盘前通过AKShare读取所有概念板块和成分股数据
    返回1概念板块dataframe,2概念板块对应成分股Dictionary
    '''
    # 1、获取概念板块--------------------------------------------------------------------
    # 获取所有概念板块
    concept_all=ak.stock_board_concept_name_em()
    # 所有概念板块保留排名、板块名称字段
    concept_all_show=concept_all[['排名','板块名称']].copy()
   
    # 2、获取成分股--------------------------------------------------------------------------
    # 新建字典，key=概念板块名，value=成分股dataframe
    dict_show={}
    # 对每一概念板块分别获取对应成分股
    for concept_name in concept_all_show['板块名称']:
        # 获取概念板块对应成分股
        stock_all = ak.stock_board_concept_cons_em(symbol = concept_name)
        # 输出dataframe仅保留代码、名称字段，存入字典
        dict_show[concept_name] = stock_all[['代码', '名称']].copy()
    #返回：1所有概念板块dataframe,2每一板块对应成分股dictionary

    print(concept_all_show)

    return concept_all_show,dict_show
 
# 启动
if __name__ == "__main__":
    get_all_concepts_stocks()
    


