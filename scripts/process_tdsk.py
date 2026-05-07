import argparse
import re
from pathlib import Path
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

from config import get_default_config, Config


class DataProcessor:
    START_DATE = pd.to_datetime('2023-07-01').date()
    END_DATE = pd.to_datetime('2023-12-31').date()

    def __init__(self, config: Config):
        self.config = config

    @staticmethod
    def extract_building(address: str) -> str:
        if not isinstance(address, str):
            return ''
        s = re.sub(r',\s*подъезд.*', '', address, flags=re.IGNORECASE)
        s = re.sub(r',\s*квартира.*', '', s, flags=re.IGNORECASE)
        s = s.strip().strip(',')
        return s

    def _normalize_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        if 'actualized_at' not in df.columns and 'scraped_at' in df.columns:
            df['actualized_at'] = df['scraped_at']
            print('Note: using `scraped_at` as `actualized_at`')

        if 'published_at' not in df.columns:
            if 'scraped_at' in df.columns:
                df['published_at'] = df['scraped_at']
                print('Note: no `published_at` found — using `scraped_at` for `published_at`')
            else:
                df['published_at'] = pd.NaT

        if 'address' not in df.columns:
            df['address'] = ''

        if 'advert_id' not in df.columns:
            if 'id' in df.columns:
                df['advert_id'] = df['id']
            elif 'object_id' in df.columns:
                df['advert_id'] = df['object_id']

        if 'room_count' not in df.columns:
            if 'rooms' in df.columns:
                df['room_count'] = df['rooms']

        return df

    def _prepare_data(self, df: pd.DataFrame) -> pd.DataFrame:
        df['actualized_at'] = pd.to_datetime(df['actualized_at'], utc=True, errors='coerce')
        df['actualized_date'] = df['actualized_at'].dt.date

        df = df[df['actualized_date'].between(self.START_DATE, self.END_DATE)].copy()

        df['building_address'] = df['address'].astype(str).apply(self.extract_building)

        df['published_at'] = pd.to_datetime(df['published_at'], utc=True, errors='coerce')
        df['published_date'] = df['published_at'].dt.date
        df['end_date'] = df['actualized_at'].dt.date

        df['start'] = df['published_date'].apply(lambda d: max(d, self.START_DATE) if pd.notna(d) else self.START_DATE)
        df['end'] = df['end_date'].apply(lambda d: min(d, self.END_DATE) if pd.notna(d) else self.END_DATE)

        return df

    def _compute_daily_active(self, df: pd.DataFrame) -> pd.DataFrame:
        valid = df[(df['start'].notna()) & (df['end'].notna()) & (df['start'] <= df['end'])].copy()

        if valid.empty:
            print('No valid events to process')
            return None

        start_events = valid[['start', 'building_address']].copy()
        start_events.columns = ['date', 'building_address']
        start_events['delta'] = 1

        end_events = valid[['end', 'building_address']].copy()
        end_events.columns = ['date', 'building_address']
        end_events['date'] = pd.to_datetime(end_events['date']) + pd.Timedelta(days=1)
        end_events['delta'] = -1
        end_events['date'] = end_events['date'].dt.date

        ev = pd.concat([start_events, end_events], ignore_index=True)
        ev['date'] = pd.to_datetime(ev['date'])
        ev['building_address'] = ev['building_address'].fillna('')

        ev = ev.groupby(['date', 'building_address'])['delta'].sum().reset_index()

        full_dates = pd.date_range(start=self.START_DATE, end=self.END_DATE)

        ev_pivot = ev.pivot(index='date', columns='building_address', values='delta').reindex(full_dates, fill_value=0).fillna(0)
        ev_pivot.index.name = 'date'
        active = ev_pivot.cumsum().astype(int)

        return active

    def _compute_monthly_by_room(self, df: pd.DataFrame) -> pd.DataFrame:
        df['month'] = pd.to_datetime(df['actualized_date'], errors='coerce').dt.strftime('%Y-%m')
        monthly = (
            df.groupby(['month', 'room_count'])['advert_id']
            .nunique()
            .unstack(fill_value=0)
            .sort_index()
        )
        return monthly

    def save_daily_active(self, active: pd.DataFrame) -> None:
        active.reset_index(inplace=True)

        active.to_csv(self.config.old_data_dir / 'daily_by_building.csv', index=False)
        active.to_excel(self.config.old_data_dir / 'daily_by_building.xlsx', index=False)

        active_long = active.melt(id_vars='date', var_name='building_address', value_name='active_count')
        active_long.rename(columns={
            'date': 'Дата',
            'building_address': 'Корпус',
            'active_count': 'Кол-во активных квартир'
        }, inplace=True)

        active_long.to_csv(self.config.old_data_dir / 'daily_by_building_long.csv', index=False)
        active_long.to_excel(self.config.old_data_dir / 'daily_by_building_long.xlsx', index=False)

    def save_monthly_by_room(self, monthly: pd.DataFrame) -> None:
        monthly.to_csv(self.config.old_data_dir / 'monthly_by_room_count.csv')
        monthly.to_excel(self.config.old_data_dir / 'monthly_by_room_count.xlsx')

        monthly_plot = monthly.copy()
        monthly_plot.index = pd.to_datetime(monthly_plot.index + '-01')

        _, ax = plt.subplots(figsize=(10, 6))
        x = np.arange(len(monthly_plot))
        bottom = np.zeros(len(monthly_plot))

        for col in monthly_plot.columns:
            vals = monthly_plot[col].values
            ax.bar(x, vals, bottom=bottom, label=str(col))
            bottom += vals

        ax.set_xticks(x)
        ax.set_xticklabels([d.strftime('%Y-%m') for d in monthly_plot.index], rotation=45)
        ax.set_xlabel('Month')
        ax.set_ylabel('Active apartments')
        ax.set_title('Monthly active apartments by room count (TДСК)')
        ax.legend(title='room_count')
        plt.tight_layout()
        plt.savefig(self.config.old_data_dir / 'monthly_by_room_count.png')
        plt.close()

    def process(self, df: pd.DataFrame) -> None:
        df = self._normalize_columns(df)
        df = self._prepare_data(df)

        active = self._compute_daily_active(df)
        if active is not None:
            self.save_daily_active(active)

        monthly = self._compute_monthly_by_room(df)
        self.save_monthly_by_room(monthly)

        print(f'Outputs saved to {self.config.old_data_dir}')


class InputResolver:
    def __init__(self, config: Config):
        self.config = config

    @staticmethod
    def read_input_dataframe(data_file: Path) -> pd.DataFrame:
        suffix = data_file.suffix.casefold()
        if suffix in {'.xlsx', '.xls'}:
            return pd.read_excel(data_file)
        if suffix in {'.csv', '.tsv', '.txt'}:
            return pd.read_csv(data_file, sep=None, engine='python')
        raise ValueError(f'Unsupported input format: {data_file.suffix}')

    @staticmethod
    def find_candidate_files(root: Path):
        search_roots = [root, root / 'data']
        candidates = []
        for search_root in search_roots:
            if search_root.exists():
                candidates.extend(search_root.glob('*.csv'))
                candidates.extend(search_root.glob('*.xlsx'))
        pref = [p for p in candidates if 'экспози' in p.name.casefold()]
        return pref or candidates

    def resolve(self, data_file: str = None, input_format: str = None) -> Path:
        if data_file:
            return Path(data_file)
        return self.config.get_old_data_file(input_format)


def main():
    parser = argparse.ArgumentParser(description='Process TDSK export and compute daily active counts')
    parser.add_argument('--data-file', help='Path to the export CSV file')
    parser.add_argument('--format', dest='input_format', choices=['csv', 'xlsx'], help='Read input from data.csv or data.xlsx')
    args = parser.parse_args()

    config = get_default_config()
    resolver = InputResolver(config)

    data_file = resolver.resolve(args.data_file, args.input_format)

    if not data_file.exists():
        candidates = resolver.find_candidate_files(config.root)
        if candidates:
            print(f'Data file not found at {data_file}')
            print('Found these data file candidates in the workspace:')
            for p in candidates:
                print(f'  - {p}')
            print('\nRun with `--format csv` or `--format xlsx`, or specify `--data-file /path/to/file`.')
        else:
            print(f'Data file not found at {data_file}')
            print('No CSV/XLSX files found in the workspace.')
        return

    df = resolver.read_input_dataframe(data_file)
    processor = DataProcessor(config)
    processor.process(df)

if __name__ == '__main__':
    main()
