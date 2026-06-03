export interface Node {
  id: string;
  name: string;
  x?: number;
  y?: number;
  floor?: string;
  building?: string;
}

export interface Floor {
  id: string;
  buildingName: string;
  name: string;
  levelLabel: string;
  imageUrl?: string;
  nodes: Node[];
}

export const mockFloors: Floor[] = [
  
];

export const getBuildings = (): string[] => {
  return [...new Set(mockFloors.map((floor) => floor.buildingName))];
};

export const getFloorsByBuilding = (buildingName: string): Floor[] => {
  return mockFloors.filter((floor) => floor.buildingName === buildingName);
};

export const getAllNodes = (): Node[] => {
  return mockFloors.flatMap(floor => floor.nodes);
};

export const getFloorById = (id: string): Floor | undefined => {
  return mockFloors.find(floor => floor.id === id);
};

export const getNodeById = (id: string): Node | undefined => {
  return getAllNodes().find(node => node.id === id);
};
