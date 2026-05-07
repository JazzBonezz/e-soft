import argparse
from pathlib import Path
import pandas as pd
import matplotlib.pyplot as plt

from config import get_default_config, Config

class DataLoader:
    def __init__(self, config: Config):
        self.config = config

    @staticmethod
    def read_file(path: Path) -> pd.DataFrame:
        suffix = path.suffix.casefold()
        if suffix in {'.xlsx', '.xls'}:
            df = pd.read_excel(path)
        else:
            df = pd.read_csv(path, sep=None, engine='python')
        return df

    def load_old(self, file_path: Path = None) -> pd.DataFrame:
        if file_path is None:
            file_path = self.config.get_old_data_file()

        df = self.read_file(file_path)
        df['room_count'] = pd.to_numeric(df['room_count'], errors='coerce')
        df['area'] = pd.to_numeric(df['area'], errors='coerce')
        df['price'] = pd.to_numeric(df['price'], errors='coerce')
        return df

    def load_new(self) -> pd.DataFrame:
        df = self.read_file(self.config.get_new_data_csv())

        if 'room_count' not in df.columns and 'rooms' in df.columns:
            df['room_count'] = df['rooms']
        if 'price' not in df.columns:
            if 'data_price' in df.columns:
                df['price'] = df['data_price']
            elif 'data_price_sale' in df.columns:
                df['price'] = df['data_price_sale']
        if 'area' not in df.columns:
            df['area'] = pd.NA

        df['room_count'] = pd.to_numeric(df['room_count'], errors='coerce')
        df['area'] = pd.to_numeric(df['area'], errors='coerce')
        df['price'] = pd.to_numeric(df['price'], errors='coerce')
        return df


class Comparator:
    def __init__(self, config: Config):
        self.config = config
        self.loader = DataLoader(config)

    @staticmethod
    def summary_counts(df: pd.DataFrame, col: str) -> pd.Series:
        s = df[col].value_counts(dropna=True).sort_index()
        return s

    @staticmethod
    def by_bins(df: pd.DataFrame, col: str, bins: list, labels: list) -> pd.Series:
        b = pd.cut(df[col].fillna(-1), bins=bins, labels=labels, include_lowest=True)
        return b.value_counts().reindex(labels, fill_value=0)

    def save_and_plot(self, series_old: pd.Series, series_new: pd.Series,
                     name: str, ylabel: str) -> None:
        comp = pd.DataFrame({'old': series_old, 'new': series_new}).fillna(0).astype(int)

        csv_path = self.config.get_comparison_path(name, 'csv')
        xlsx_path = self.config.get_comparison_path(name, 'xlsx')
        png_path = self.config.get_comparison_path(name, 'png')

        comp.to_csv(csv_path)
        comp.to_excel(xlsx_path)

        ax = comp.plot(kind='bar', figsize=(8, 5))
        ax.set_ylabel(ylabel)
        ax.set_title(f'Old vs New — {name}')
        plt.tight_layout()
        plt.savefig(png_path)
        plt.close()

    def compare(self, old: pd.DataFrame, new: pd.DataFrame) -> None:
        old_rooms = self.summary_counts(old, 'room_count')
        new_rooms = self.summary_counts(new, 'room_count')
        self.save_and_plot(old_rooms, new_rooms, 'room_count', 'Count of apartments')

        old_area = self.by_bins(old, 'area', self.config.area_bins, self.config.area_labels)
        new_area = self.by_bins(new, 'area', self.config.area_bins, self.config.area_labels)
        self.save_and_plot(old_area, new_area, 'area_bins', 'Count of apartments')

        old_price = self.by_bins(old, 'price', self.config.price_bins, self.config.price_labels)
        new_price = self.by_bins(new, 'price', self.config.price_bins, self.config.price_labels)
        self.save_and_plot(old_price, new_price, 'price_bins', 'Count of apartments')


def main():
    parser = argparse.ArgumentParser(description='Compare old dataset with newly scraped sample')
    parser.add_argument('--format', choices=['csv', 'xlsx'], help='Load old data from data.csv or data.xlsx')
    args = parser.parse_args()

    config = get_default_config()
    comparator = Comparator(config)

    try:
        old = comparator.loader.load_old(config.get_old_data_file(args.format))
        new = comparator.loader.load_new()
    except FileNotFoundError as e:
        print(f'Error: {e}')
        return

    comparator.compare(old, new)
    print(f'Comparisons saved to {config.compare_dir}')


if __name__ == '__main__':
    main()
